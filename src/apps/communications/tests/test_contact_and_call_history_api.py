from typing import TYPE_CHECKING, cast

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.models import (
    CallMode,
    CallParticipant,
    CallSession,
    CallStatus,
    Conversation,
    ConversationParticipant,
    ConversationType,
    Message,
)
from apps.users.models import Friendship, Role, User, UserProfile, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def authenticate_as(client: APIClient, user: User) -> None:
    client.force_authenticate(user=cast("AbstractBaseUser", user))


def create_client_user(email: str) -> User:
    user = User.create_user(email=email, full_name=email.split("@", maxsplit=1)[0])
    UserRole.objects.create(user=user, role=Role.objects.get(code="CLIENT"))
    return user


@pytest.mark.django_db
def test_chat_contacts_only_lists_users_from_conversations_with_messages() -> None:
    user = create_client_user("chat-user@example.com")
    chatted_user = create_client_user("chatted@example.com")
    empty_conversation_user = create_client_user("empty@example.com")
    conversation = Conversation.objects.create(
        conversation_type=ConversationType.ONE_TO_ONE,
        direct_key=f"{user.pk}:{chatted_user.pk}",
        created_by=user,
    )
    ConversationParticipant.objects.create(conversation=conversation, user=user)
    ConversationParticipant.objects.create(
        conversation=conversation,
        user=chatted_user,
    )
    Message.objects.create(
        conversation=conversation,
        sender=chatted_user,
        message_type="text",
        message_text="Hello",
    )
    empty_conversation = Conversation.objects.create(
        conversation_type=ConversationType.ONE_TO_ONE,
        direct_key=f"{user.pk}:{empty_conversation_user.pk}",
        created_by=user,
    )
    ConversationParticipant.objects.create(
        conversation=empty_conversation,
        user=user,
    )
    ConversationParticipant.objects.create(
        conversation=empty_conversation,
        user=empty_conversation_user,
    )
    client = APIClient()
    authenticate_as(client, user)

    photo = "https://example.com/chat-avatar.png"
    UserProfile.objects.update_or_create(
        user=chatted_user, defaults={"profile_photo_url": photo}
    )

    response = client.get("/api/v1/communications/chat-contacts/")

    assert response.status_code == 200
    assert [(item["id"], item["profile_photo_url"]) for item in response.data] == [
        (str(chatted_user.pk), photo)
    ]


@pytest.mark.django_db
def test_two_users_can_accept_friend_request_and_exchange_chat_messages() -> None:
    sender = create_client_user("friend-sender@example.com")
    receiver = create_client_user("friend-receiver@example.com")
    sender_client = APIClient()
    receiver_client = APIClient()
    authenticate_as(sender_client, sender)
    authenticate_as(receiver_client, receiver)

    create_request_response = sender_client.post(
        "/api/v1/users/friend-requests/",
        {"receiver_id": str(receiver.pk)},
        format="json",
    )

    assert create_request_response.status_code == 201
    request_id = create_request_response.data["id"]
    incoming_requests_response = receiver_client.get(
        "/api/v1/users/friend-requests/?direction=incoming&status=pending"
    )
    assert incoming_requests_response.status_code == 200
    assert [item["id"] for item in incoming_requests_response.data] == [request_id]

    accept_response = receiver_client.post(
        f"/api/v1/users/friend-requests/{request_id}/accept/"
    )

    assert accept_response.status_code == 200
    assert accept_response.data["status"] == "accepted"
    sender_friends_response = sender_client.get("/api/v1/users/friends/")
    receiver_friends_response = receiver_client.get("/api/v1/users/friends/")
    assert sender_friends_response.status_code == 200
    assert receiver_friends_response.status_code == 200
    assert [item["id"] for item in sender_friends_response.data] == [str(receiver.pk)]
    assert [item["id"] for item in receiver_friends_response.data] == [str(sender.pk)]

    conversation_response = sender_client.post(
        "/api/v1/communications/conversations/",
        {
            "conversation_type": "one_to_one",
            "participant_ids": [str(receiver.pk)],
        },
        format="json",
    )

    assert conversation_response.status_code == 201
    conversation_id = conversation_response.data["id"]
    sender_message_response = sender_client.post(
        f"/api/v1/communications/conversations/{conversation_id}/messages/",
        {"message_text": "Hello"},
        format="json",
    )
    receiver_message_response = receiver_client.post(
        f"/api/v1/communications/conversations/{conversation_id}/messages/",
        {"message_text": "Hi"},
        format="json",
    )

    assert sender_message_response.status_code == 201
    assert receiver_message_response.status_code == 201
    sender_messages_response = sender_client.get(
        f"/api/v1/communications/conversations/{conversation_id}/messages/"
    )
    receiver_messages_response = receiver_client.get(
        f"/api/v1/communications/conversations/{conversation_id}/messages/"
    )
    assert sender_messages_response.status_code == 200
    assert receiver_messages_response.status_code == 200
    assert {message["message_text"] for message in sender_messages_response.data} == {
        "Hello",
        "Hi",
    }
    assert {message["message_text"] for message in receiver_messages_response.data} == {
        "Hello",
        "Hi",
    }

    sender_contacts_response = sender_client.get(
        "/api/v1/communications/chat-contacts/"
    )
    receiver_contacts_response = receiver_client.get(
        "/api/v1/communications/chat-contacts/"
    )
    assert sender_contacts_response.status_code == 200
    assert receiver_contacts_response.status_code == 200
    assert [item["id"] for item in sender_contacts_response.data] == [str(receiver.pk)]
    assert [item["id"] for item in receiver_contacts_response.data] == [str(sender.pk)]


@pytest.mark.django_db
@pytest.mark.parametrize("viewer_role", ["CLIENT", "CREATOR"])
@pytest.mark.parametrize("portrait_mode", ["photo", "avatar", "default"])
def test_selected_contact_portrait_is_available_to_both_roles(
    viewer_role: str, portrait_mode: str
) -> None:
    viewer = User.create_user(email="photo-viewer@example.com")
    UserRole.objects.create(user=viewer, role=Role.objects.get(code=viewer_role))
    contact = create_client_user("photo-contact@example.com")
    photo_url = "https://example.com/contact.jpg"
    avatar = {
        "catalog": "client",
        "hair": 0,
        "skin": 0,
        "outfit": 0,
        "accessory": 0,
        "beard": 0,
    }
    UserProfile.objects.update_or_create(
        user=contact,
        defaults={
            "portrait_mode": portrait_mode,
            "display_name": "Public Contact Name",
            "profile_photo_url": photo_url,
            "avatar_config": avatar,
            "gender": "female",
        },
    )
    low_id, high_id = sorted((viewer.pk, contact.pk), key=str)
    Friendship.objects.create(user_low_id=low_id, user_high_id=high_id)
    call = CallSession.objects.create(
        call_type="audio",
        call_mode=CallMode.ONE_TO_ONE,
        call_status=CallStatus.ENDED,
        caller=contact,
        receiver=viewer,
    )
    CallParticipant.objects.create(
        call_session=call, user=contact, participant_role="caller"
    )
    CallParticipant.objects.create(call_session=call, user=viewer)

    client = APIClient()
    authenticate_as(client, viewer)
    friends = client.get("/api/v1/users/friends/")
    recent = client.get("/api/v1/communications/calls/")
    profile = client.get(f"/api/v1/users/{contact.pk}/profile/")

    assert friends.status_code == recent.status_code == profile.status_code == 200
    for portrait in (friends.data[0], recent.data[0]["counterparty"], profile.data):
        assert portrait["display_name"] == "Public Contact Name"
        assert portrait["profile_photo_url"] == (
            photo_url if portrait_mode == "photo" else None
        )
        assert portrait["avatar_config"] == (
            avatar if portrait_mode == "avatar" else None
        )
        assert portrait["default_portrait"] == (
            "female" if portrait_mode == "default" else "neutral"
        )


@pytest.mark.django_db
def test_call_history_filters_and_recipient_can_mark_call_missed() -> None:
    user = create_client_user("call-user@example.com")
    incoming_user = create_client_user("caller@example.com")
    outgoing_user = create_client_user("callee@example.com")
    photo_url = "https://example.com/caller.jpg"
    UserProfile.objects.update_or_create(
        user=incoming_user, defaults={"profile_photo_url": photo_url}
    )
    missed_call = CallSession.objects.create(
        call_type="audio",
        call_mode=CallMode.ONE_TO_ONE,
        call_status=CallStatus.RINGING,
        caller=incoming_user,
        receiver=user,
    )
    CallParticipant.objects.create(
        call_session=missed_call,
        user=incoming_user,
        participant_role="caller",
    )
    CallParticipant.objects.create(call_session=missed_call, user=user)
    rejected_caller = create_client_user("rejected-caller@example.com")
    rejected_call = CallSession.objects.create(
        call_type="audio",
        call_mode=CallMode.ONE_TO_ONE,
        call_status=CallStatus.RINGING,
        caller=rejected_caller,
        receiver=user,
    )
    CallParticipant.objects.create(
        call_session=rejected_call,
        user=rejected_caller,
        participant_role="caller",
    )
    CallParticipant.objects.create(call_session=rejected_call, user=user)
    successful_call = CallSession.objects.create(
        call_type="video",
        call_mode=CallMode.ONE_TO_ONE,
        call_status=CallStatus.ENDED,
        caller=user,
        receiver=outgoing_user,
        answered_at=timezone.now(),
        ended_at=timezone.now(),
        duration_seconds=42,
    )
    CallParticipant.objects.create(
        call_session=successful_call,
        user=user,
        participant_role="caller",
    )
    CallParticipant.objects.create(call_session=successful_call, user=outgoing_user)
    client = APIClient()
    authenticate_as(client, user)

    incoming_calls = client.get("/api/v1/communications/calls/?category=incoming")
    assert incoming_calls.status_code == 200
    assert {item["id"] for item in incoming_calls.data} == {
        str(missed_call.pk),
        str(rejected_call.pk),
    }

    missed_response = client.post(
        f"/api/v1/communications/calls/{missed_call.pk}/missed/"
    )

    assert missed_response.status_code == 200
    assert missed_response.data["call_status"] == CallStatus.MISSED
    assert str(missed_response.data["counterparty"]["id"]) == str(incoming_user.pk)
    assert missed_response.data["counterparty"]["profile_photo_url"] == photo_url

    rejected_response = client.post(
        f"/api/v1/communications/calls/{rejected_call.pk}/reject/"
    )
    assert rejected_response.status_code == 200
    assert rejected_response.data["call_status"] == CallStatus.REJECTED

    missed_history = client.get(
        "/api/v1/communications/calls/?category=missed&call_type=audio"
    )
    successful_history = client.get(
        "/api/v1/communications/calls/?category=successful&call_type=video"
    )

    assert [item["id"] for item in missed_history.data] == [str(missed_call.pk)]
    assert [item["id"] for item in successful_history.data] == [str(successful_call.pk)]


@pytest.mark.django_db
def test_caller_join_does_not_answer_a_one_to_one_call() -> None:
    caller = create_client_user("joining-caller@example.com")
    receiver = create_client_user("joining-receiver@example.com")
    call = CallSession.objects.create(
        call_type="audio",
        call_mode=CallMode.ONE_TO_ONE,
        call_status=CallStatus.RINGING,
        caller=caller,
        receiver=receiver,
    )
    CallParticipant.objects.create(
        call_session=call,
        user=caller,
        participant_role="caller",
    )
    CallParticipant.objects.create(call_session=call, user=receiver)
    dao = DjangoCommunicationsDAO()

    dao.join_call(caller, call)

    call.refresh_from_db()
    assert call.call_status == CallStatus.RINGING
    assert call.answered_at is None
    assert call.started_at is None

    dao.join_call(receiver, call)

    call.refresh_from_db()
    assert call.call_status == CallStatus.ACCEPTED
    assert call.answered_at is not None
    assert call.started_at is not None


@pytest.mark.django_db
def test_inbox_orders_threads_and_marks_only_visible_messages_read() -> None:
    sender = create_client_user("inbox-sender@example.com")
    receiver = create_client_user("inbox-receiver@example.com")
    outsider = create_client_user("inbox-outsider@example.com")
    send = APIClient()
    receive = APIClient()
    authenticate_as(send, sender)
    authenticate_as(receive, receiver)

    root = "/api/v1/communications/conversations/"
    direct = send.post(
        root,
        {"conversation_type": "one_to_one", "participant_ids": [str(receiver.pk)]},
        format="json",
    )
    group = send.post(
        root,
        {
            "conversation_type": "group",
            "participant_ids": [str(receiver.pk)],
            "title": "Weekend",
        },
        format="json",
    )
    assert direct.status_code == group.status_code == 201
    direct_id = direct.data["id"]
    group_id = group.data["id"]
    older = send.post(
        f"{root}{direct_id}/messages/", {"message_text": "First"}, format="json"
    )
    newer = send.post(
        f"{root}{direct_id}/messages/", {"message_text": "Latest"}, format="json"
    )
    assert older.status_code == newer.status_code == 201

    inbox = receive.get(root)
    assert inbox.status_code == 200
    assert [item["id"] for item in inbox.data] == [direct_id, group_id]
    thread = inbox.data[0]
    assert thread["participants"][0]["user"]["id"] == str(sender.pk)
    assert thread["last_message"]["message_text"] == "Latest"
    assert thread["unread_count"] == 2
    assert inbox.data[1]["title"] == "Weekend"

    path = f"{root}{direct_id}/read/"
    assert (
        receive.post(path, {"message_id": older.data["id"]}, format="json").status_code
        == 204
    )
    assert receive.get(root).data[0]["unread_count"] == 1
    assert (
        receive.post(path, {"message_id": newer.data["id"]}, format="json").status_code
        == 204
    )
    assert (
        receive.post(path, {"message_id": older.data["id"]}, format="json").status_code
        == 204
    )
    assert receive.get(root).data[0]["unread_count"] == 0
    assert (
        receive.post(
            f"{root}{group_id}/read/", {"message_id": newer.data["id"]}, format="json"
        ).status_code
        == 404
    )

    stranger = APIClient()
    authenticate_as(stranger, outsider)
    assert stranger.get(root).data == []
    assert (
        stranger.post(path, {"message_id": newer.data["id"]}, format="json").status_code
        == 404
    )


@pytest.mark.django_db
def test_call_availability_is_saved_and_applies_by_call_type() -> None:
    caller = create_client_user("availability-caller@example.com")
    receiver = create_client_user("availability-receiver@example.com")
    client = APIClient()
    authenticate_as(client, receiver)

    response = client.patch(
        "/api/v1/users/me/preferences/",
        {"audio_calls_enabled": False},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["audio_calls_enabled"] is False
    assert response.data["video_calls_enabled"] is True

    dao = DjangoCommunicationsDAO()
    with pytest.raises(ValidationError, match="unavailable"):
        dao.create_call(caller, "audio", receiver.pk, None)
    assert not CallSession.objects.filter(caller=caller, receiver=receiver).exists()

    call = dao.create_call(caller, "video", receiver.pk, None)
    assert call.receiver == receiver


@pytest.mark.django_db
def test_conversation_pin_is_private_and_sorts_the_inbox_for_both_roles() -> None:
    client = create_client_user("pin-client@example.com")
    creator = User.create_user(email="pin-creator@example.com", full_name="Creator")
    UserRole.objects.create(user=creator, role=Role.objects.get(code="CREATOR"))
    outsider = create_client_user("pin-outsider@example.com")
    thread = Conversation.objects.create(
        conversation_type=ConversationType.ONE_TO_ONE, created_by=client
    )
    newer = Conversation.objects.create(
        conversation_type=ConversationType.GROUP, created_by=client
    )
    for conversation in (thread, newer):
        for user in (client, creator):
            ConversationParticipant.objects.create(conversation=conversation, user=user)

    root = "/api/v1/communications/conversations/"
    path = f"{root}{thread.pk}/pin/"
    api = APIClient()
    authenticate_as(api, outsider)
    assert api.put(path, {"is_pinned": True}, format="json").status_code == 404

    for viewer, other in ((client, creator), (creator, client)):
        authenticate_as(api, viewer)
        assert api.put(path, {}, format="json").status_code == 400
        for _ in range(2):
            assert api.put(path, {"is_pinned": True}, format="json").status_code == 204
        inbox = api.get(root).data
        assert [item["id"] for item in inbox] == [str(thread.pk), str(newer.pk)]
        assert inbox[0]["is_pinned"] is True

        authenticate_as(api, other)
        inbox = api.get(root).data
        assert [item["id"] for item in inbox] == [str(newer.pk), str(thread.pk)]
        assert inbox[1]["is_pinned"] is False

        authenticate_as(api, viewer)
        assert api.put(path, {"is_pinned": False}, format="json").status_code == 204
        inbox = api.get(root).data
        assert [item["id"] for item in inbox] == [str(newer.pk), str(thread.pk)]
        assert inbox[1]["is_pinned"] is False


@pytest.mark.django_db
@pytest.mark.parametrize("actor_role", ["CLIENT", "CREATOR"])
@pytest.mark.parametrize("action", ["clear", "delete"])
def test_conversation_history_actions_only_affect_the_acting_member(
    actor_role: str, action: str
) -> None:
    client = create_client_user("history-client@example.com")
    creator = User.create_user(email="history-creator@example.com", full_name="Creator")
    UserRole.objects.create(user=creator, role=Role.objects.get(code="CREATOR"))
    low_id, high_id = sorted((client.pk, creator.pk))
    friendship = Friendship.objects.create(user_low_id=low_id, user_high_id=high_id)
    actor, peer = (client, creator) if actor_role == "CLIENT" else (creator, client)
    dao = DjangoCommunicationsDAO()
    conversation = dao.create_conversation(
        actor, [peer.pk], ConversationType.ONE_TO_ONE.value, None
    )
    before = dao.create_message(peer, conversation.pk, {"message_text": "Before"})
    root = "/api/v1/communications/conversations/"
    history_path = f"{root}{conversation.pk}/history/"
    messages_path = f"{root}{conversation.pk}/messages/"
    api = APIClient()
    outsider = create_client_user("history-outsider@example.com")
    authenticate_as(api, outsider)
    assert api.post(history_path, {"action": action}, format="json").status_code == 404
    authenticate_as(api, actor)
    assert (
        api.put(
            f"{root}{conversation.pk}/pin/", {"is_pinned": True}, format="json"
        ).status_code
        == 204
    )
    assert api.post(history_path, {"action": action}, format="json").status_code == 204
    assert api.get(messages_path).data == []
    inbox = api.get(root).data
    if action == "delete":
        assert inbox == []
    else:
        assert len(inbox) == 1
        assert inbox[0]["last_message"] is None
        assert inbox[0]["last_message_at"] is None
        assert inbox[0]["unread_count"] == 0
        assert inbox[0]["is_pinned"] is True

    authenticate_as(api, peer)
    assert [item["id"] for item in api.get(messages_path).data] == [str(before.pk)]
    assert api.get(root).data[0]["last_message"]["id"] == str(before.pk)
    assert Friendship.objects.filter(pk=friendship.pk).exists()

    after = dao.create_message(peer, conversation.pk, {"message_text": "After"})
    authenticate_as(api, actor)
    assert [item["id"] for item in api.get(messages_path).data] == [str(after.pk)]
    inbox = api.get(root).data
    assert len(inbox) == 1
    assert inbox[0]["last_message"]["id"] == str(after.pk)
    assert inbox[0]["unread_count"] == 1
    assert inbox[0]["is_pinned"] is (action == "clear")


@pytest.mark.django_db
def test_direct_message_receipts_progress_from_sent_to_delivered_to_read() -> None:
    sender = create_client_user("receipt-sender@example.com")
    recipient = create_client_user("receipt-recipient@example.com")
    dao = DjangoCommunicationsDAO()
    chat = dao.create_conversation(
        sender, [recipient.pk], ConversationType.ONE_TO_ONE.value, None
    )
    first = dao.create_message(sender, chat.pk, {"message_text": "First"})
    second = dao.create_message(sender, chat.pk, {"message_text": "Second"})

    root = "/api/v1/communications/conversations/"
    messages = f"{root}{chat.pk}/messages/"
    read = f"{root}{chat.pk}/read/"
    authenticated_sender = APIClient()
    authenticated_recipient = APIClient()
    authenticate_as(authenticated_sender, sender)
    authenticate_as(authenticated_recipient, recipient)

    def receipts() -> list[str]:
        response = authenticated_sender.get(messages)
        assert response.status_code == 200
        statuses = [item["receipt_status"] for item in response.data]
        inbox = authenticated_sender.get(root)
        assert inbox.status_code == 200
        assert inbox.data[0]["last_message"]["receipt_status"] == statuses[0]
        return statuses

    assert receipts() == ["sent", "sent"]
    for message in (second, first):
        assert (
            authenticated_recipient.post(
                read,
                {"message_id": str(message.pk), "delivered_only": True},
                format="json",
            ).status_code
            == 204
        )
    assert receipts() == ["delivered", "delivered"]
    assert authenticated_recipient.get(root).data[0]["unread_count"] == 2

    assert (
        authenticated_recipient.post(
            read, {"message_id": str(first.pk)}, format="json"
        ).status_code
        == 204
    )
    assert receipts() == ["delivered", "read"]
    assert authenticated_recipient.get(root).data[0]["unread_count"] == 1
    assert (
        authenticated_recipient.post(
            read, {"message_id": str(second.pk)}, format="json"
        ).status_code
        == 204
    )
    assert receipts() == ["read", "read"]
    assert authenticated_recipient.get(root).data[0]["unread_count"] == 0
