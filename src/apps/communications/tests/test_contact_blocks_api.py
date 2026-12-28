from typing import TYPE_CHECKING, cast

import pytest
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.models import ConversationType
from apps.users.models import Role, User, UserRole

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def contact(role: str) -> User:
    user = User.objects.create()
    UserRole.objects.create(user=user, role=Role.objects.get(code=role))
    return user


def authenticate(client: APIClient, user: User) -> None:
    client.force_authenticate(user=cast("AbstractBaseUser", user))


@pytest.mark.django_db
@pytest.mark.parametrize("scope", ["both", "calls", "messages"])
def test_contact_block_applies_in_both_directions_and_can_be_removed(
    scope: str,
) -> None:
    caller = contact("CLIENT")
    creator = contact("CREATOR")
    dao = DjangoCommunicationsDAO()
    chat = dao.create_conversation(
        caller, [creator.pk], ConversationType.ONE_TO_ONE.value, None
    )
    ringing = dao.create_call(caller, "audio", creator.pk, None)
    client = APIClient()
    authenticate(client, creator)
    block_url = f"/api/v1/communications/blocks/{caller.pk}/"
    assert client.get(block_url).data == {"scope": None}
    assert client.put(block_url, {"scope": scope}, format="json").data == {
        "scope": scope
    }
    assert client.get(block_url).data == {"scope": scope}
    incoming = client.get("/api/v1/communications/calls/?category=incoming")
    assert [item["id"] for item in incoming.data] == (
        [str(ringing.pk)] if scope == "messages" else []
    )

    messages = f"/api/v1/communications/conversations/{chat.pk}/messages/"
    for sender, receiver in ((caller, creator), (creator, caller)):
        authenticate(client, sender)
        response = client.post(messages, {"message_text": "Hello"}, format="json")
        assert response.status_code == (201 if scope == "calls" else 403)
        if scope in {"calls", "both"}:
            with pytest.raises(PermissionDenied):
                dao.create_call(sender, "video", receiver.pk, None)

    if scope == "messages":
        assert dao.create_call(creator, "video", caller.pk, None).receiver == caller
    else:
        with pytest.raises(PermissionDenied):
            dao.join_call(creator, ringing)

    authenticate(client, caller)
    assert client.get(f"/api/v1/communications/blocks/{creator.pk}/").data == {
        "scope": None
    }
    authenticate(client, creator)
    assert client.delete(block_url).status_code == 204
    assert (
        client.post(messages, {"message_text": "Unblocked"}, format="json").status_code
        == 201
    )
    assert dao.create_call(caller, "video", creator.pk, None).receiver == creator


@pytest.mark.django_db
def test_deleting_chat_during_block_hides_history_for_the_blocker_only() -> None:
    blocker = contact("CLIENT")
    peer = contact("CREATOR")
    dao = DjangoCommunicationsDAO()
    chat = dao.create_conversation(
        blocker, [peer.pk], ConversationType.ONE_TO_ONE.value, None
    )
    before = dao.create_message(peer, chat.pk, {"message_text": "Before block"})
    api = APIClient()
    authenticate(api, blocker)
    block_url = f"/api/v1/communications/blocks/{peer.pk}/"
    assert (
        api.put(
            block_url, {"scope": "calls", "delete_chat": True}, format="json"
        ).status_code
        == 200
    )
    assert list(dao.list_messages(blocker, chat.pk)) == []
    assert list(dao.list_conversations(blocker)) == []
    assert list(dao.list_messages(peer, chat.pk)) == [before]
    assert list(dao.list_conversations(peer)) == [chat]

    after = dao.create_message(peer, chat.pk, {"message_text": "After block"})
    assert list(dao.list_messages(blocker, chat.pk)) == [after]
    inbox = api.get("/api/v1/communications/conversations/")
    assert inbox.status_code == 200
    assert [entry["unread_count"] for entry in inbox.data] == [1]


@pytest.mark.django_db
def test_one_account_cannot_remove_the_other_accounts_block() -> None:
    first = contact("CLIENT")
    second = contact("CREATOR")
    api = APIClient()
    authenticate(api, first)
    assert (
        api.put(
            f"/api/v1/communications/blocks/{first.pk}/",
            {"scope": "both"},
            format="json",
        ).status_code
        == 400
    )
    assert (
        api.put(
            f"/api/v1/communications/blocks/{second.pk}/",
            {"scope": "both"},
            format="json",
        ).status_code
        == 200
    )

    authenticate(api, second)
    assert api.delete(f"/api/v1/communications/blocks/{first.pk}/").status_code == 204
    with pytest.raises(PermissionDenied):
        DjangoCommunicationsDAO().create_call(second, "audio", first.pk, None)


@pytest.mark.django_db
def test_blocklist_only_shows_own_blocks_and_reflects_updates() -> None:
    owner = contact("CLIENT")
    blocked = contact("CREATOR")
    other = contact("CREATOR")
    api = APIClient()
    list_url = "/api/v1/communications/blocks/"
    target_url = f"{list_url}{blocked.pk}/"

    authenticate(api, other)
    assert (
        api.put(f"{list_url}{owner.pk}/", {"scope": "both"}, format="json").status_code
        == 200
    )
    authenticate(api, owner)
    assert api.get(list_url).data == []
    assert api.put(target_url, {"scope": "messages"}, format="json").status_code == 200

    listed = api.get(list_url).data
    assert len(listed) == 1
    assert listed[0]["blocked"]["id"] == str(blocked.pk)
    assert listed[0]["scope"] == "messages"
    assert listed[0]["created_at"]

    assert api.put(target_url, {"scope": "calls"}, format="json").status_code == 200
    updated = api.get(list_url).data
    assert updated[0]["scope"] == "calls"
    assert updated[0]["created_at"] == listed[0]["created_at"]

    assert api.delete(target_url).status_code == 204
    assert api.get(list_url).data == []
