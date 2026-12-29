from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient
from rest_framework.throttling import ScopedRateThrottle

from apps.users.models import (
    AppLanguage,
    FriendRequest,
    FriendRequestStatus,
    Friendship,
    InterestCategory,
    Role,
    User,
    UserFollow,
    UserProfile,
    UserRole,
)

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser


def authenticate_as(client: APIClient, user: User) -> None:
    client.force_authenticate(user=cast("AbstractBaseUser", user))


def create_role_user(email: str, role_code: str) -> User:
    user = User.create_user(email=email, full_name=email.split("@", maxsplit=1)[0])
    role = Role.objects.get(code=role_code)
    UserRole.objects.create(user=user, role=role)
    return user


def create_friendship(first: User, second: User) -> Friendship:
    low_id, high_id = sorted((first.pk, second.pk), key=str)
    return Friendship.objects.create(user_low_id=low_id, user_high_id=high_id)


@pytest.mark.django_db
def test_username_is_unique_regardless_of_case() -> None:
    User.objects.create(user_name="UniqueName")

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create(user_name="uniquename")


@pytest.mark.django_db
def test_creator_and_client_discovery_is_role_restricted() -> None:
    client_user = create_role_user("client@example.com", "CLIENT")
    creator_user = create_role_user("creator@example.com", "CREATOR")
    another_client = create_role_user("another-client@example.com", "CLIENT")
    music = InterestCategory.objects.create(code="music", name="Music")
    client_profile, _ = UserProfile.objects.get_or_create(user=another_client)
    client_profile.interests.add(music)
    photo = "https://example.com/directory-avatar.png"
    UserProfile.objects.update_or_create(
        user=creator_user, defaults={"profile_photo_url": photo}
    )
    client = APIClient()

    authenticate_as(client, client_user)
    creators_response = client.get("/api/v1/users/creators/")
    forbidden_clients_response = client.get("/api/v1/users/clients/")

    assert creators_response.status_code == 200
    assert [
        (item["id"], item["profile_photo_url"]) for item in creators_response.data
    ] == [(str(creator_user.pk), photo)]
    assert forbidden_clients_response.status_code == 403

    authenticate_as(client, creator_user)
    clients_response = client.get("/api/v1/users/clients/")

    assert clients_response.status_code == 200
    assert {item["id"] for item in clients_response.data} == {
        str(client_user.pk),
        str(another_client.pk),
    }
    assert all(item["profile_photo_url"] is None for item in clients_response.data)
    filtered_clients_response = client.get("/api/v1/users/clients/?category=music")
    newest_clients_response = client.get("/api/v1/users/clients/?sort=new")
    assert [item["id"] for item in filtered_clients_response.data] == [
        str(another_client.pk)
    ]
    assert [item["id"] for item in newest_clients_response.data] == [
        str(another_client.pk),
        str(client_user.pk),
    ]


@pytest.mark.django_db
def test_recent_creators_are_listed_newest_first_for_creators() -> None:
    viewer = create_role_user("viewer@example.com", "CREATOR")
    older = create_role_user("older@example.com", "CREATOR")
    newer = create_role_user("newer@example.com", "CREATOR")
    client_user = create_role_user("client@example.com", "CLIENT")
    client = APIClient()

    authenticate_as(client, viewer)
    response = client.get("/api/v1/users/creators/recent/")
    assert response.status_code == 200
    assert [item["id"] for item in response.data] == [str(newer.pk), str(older.pk)]
    assert all(item["joined_at"] for item in response.data)

    authenticate_as(client, client_user)
    assert client.get("/api/v1/users/creators/recent/").status_code == 403


@pytest.mark.django_db
def test_follow_and_friend_request_lifecycle() -> None:
    sender = create_role_user("sender@example.com", "CLIENT")
    receiver = create_role_user("receiver@example.com", "CREATOR")
    photo_url = "https://example.com/sender.jpg"
    UserProfile.objects.update_or_create(
        user=sender, defaults={"profile_photo_url": photo_url}
    )
    client = APIClient()
    authenticate_as(client, sender)

    follow_response = client.post(f"/api/v1/users/{receiver.pk}/follow/")

    assert follow_response.status_code == 201
    assert UserFollow.objects.filter(follower=sender, followed=receiver).exists()
    followers_response = client.get("/api/v1/users/me/followers/")
    assert followers_response.status_code == 200
    assert followers_response.data == []

    authenticate_as(client, receiver)
    following_response = client.get("/api/v1/users/me/following/")
    assert following_response.status_code == 200
    assert following_response.data == []
    follower_response = client.get("/api/v1/users/me/followers/")
    assert [item["id"] for item in follower_response.data] == [str(sender.pk)]

    authenticate_as(client, sender)
    request_response = client.post(
        "/api/v1/users/friend-requests/",
        {"receiver_id": str(receiver.pk)},
        format="json",
    )
    assert request_response.status_code == 201
    request_id = UUID(request_response.data["id"])
    assert FriendRequest.objects.filter(
        pk=request_id,
        sender=sender,
        receiver=receiver,
        status="pending",
    ).exists()

    authenticate_as(client, receiver)
    accept_response = client.post(f"/api/v1/users/friend-requests/{request_id}/accept/")

    assert accept_response.status_code == 200
    assert accept_response.data["status"] == "accepted"
    assert accept_response.data["sender"]["profile_photo_url"] == photo_url
    friends_response = client.get("/api/v1/users/friends/")
    assert friends_response.data[0]["profile_photo_url"] == photo_url
    low_id, high_id = sorted((sender.pk, receiver.pk), key=str)
    assert Friendship.objects.filter(
        user_low_id=low_id,
        user_high_id=high_id,
    ).exists()


@pytest.mark.django_db
def test_admin_managed_interest_categories_filter_friends() -> None:
    admin = create_role_user("interest-admin@example.com", "ADMIN")
    user = create_role_user("interest-user@example.com", "CLIENT")
    music_friend = create_role_user("music-friend@example.com", "CLIENT")
    travel_friend = create_role_user("travel-friend@example.com", "CLIENT")
    client = APIClient()

    authenticate_as(client, admin)
    music_response = client.post(
        "/api/v1/admin/interest-categories/",
        {"code": "music", "name": "Music"},
        format="json",
    )
    travel_response = client.post(
        "/api/v1/admin/interest-categories/",
        {"code": "travel", "name": "Travel"},
        format="json",
    )

    assert music_response.status_code == 201
    assert travel_response.status_code == 201
    music_category = InterestCategory.objects.get(code="music")
    travel_category = InterestCategory.objects.get(code="travel")

    authenticate_as(client, user)
    assert client.get("/api/v1/admin/interest-categories/").status_code == 403
    category_list = client.get("/api/v1/users/interest-categories/")
    assert {item["code"] for item in category_list.data} == {"music", "travel"}
    profile_response = client.patch(
        "/api/v1/users/me/profile/",
        {"interests": [str(music_category.pk)]},
        format="json",
    )
    assert profile_response.status_code == 200
    assert [str(category_id) for category_id in profile_response.data["interests"]] == [
        str(music_category.pk)
    ]

    music_profile, _ = UserProfile.objects.get_or_create(user=music_friend)
    travel_profile, _ = UserProfile.objects.get_or_create(user=travel_friend)
    music_profile.interests.add(music_category)
    travel_profile.interests.add(travel_category)
    create_friendship(user, music_friend)
    create_friendship(user, travel_friend)

    filtered_friends = client.get("/api/v1/users/friends/?category=music")
    all_friends = client.get("/api/v1/users/friends/")

    assert filtered_friends.status_code == 200
    assert [item["id"] for item in filtered_friends.data] == [str(music_friend.pk)]
    assert {item["id"] for item in all_friends.data} == {
        str(music_friend.pk),
        str(travel_friend.pk),
    }

    authenticate_as(client, admin)
    deactivate_response = client.delete(
        f"/api/v1/admin/interest-categories/{music_category.pk}/"
    )
    assert deactivate_response.status_code == 204
    authenticate_as(client, user)
    assert [
        item["code"] for item in client.get("/api/v1/users/interest-categories/").data
    ] == ["travel"]
    inactive_interest_response = client.patch(
        "/api/v1/users/me/profile/",
        {"interests": [str(music_category.pk)]},
        format="json",
    )
    assert inactive_interest_response.status_code == 400


@pytest.mark.django_db
def test_public_profile_and_outgoing_request_cancellation() -> None:
    sender = create_role_user("profile-viewer@example.com", "CLIENT")
    target = create_role_user("profile-target@example.com", "CREATOR")
    category = InterestCategory.objects.create(code="music", name="Music")
    language = AppLanguage.objects.get(language_code="te")
    profile, _ = UserProfile.objects.get_or_create(user=target)
    profile.display_name = "Profile Name"
    profile.profile_photo_url = "https://example.com/avatar.png"
    profile.bio = "Likes music and quiet places."
    profile.interests.add(category)
    profile.languages.add(language)
    profile.save()

    client = APIClient()
    authenticate_as(client, sender)
    profile_response = client.get(f"/api/v1/users/{target.pk}/profile/")

    assert profile_response.status_code == 200
    assert profile_response.data == {
        "id": str(target.pk),
        "full_name": target.full_name,
        "user_name": target.user_name,
        "display_name": "Profile Name",
        "is_deleted": False,
        "profile_photo_url": "https://example.com/avatar.png",
        "avatar_config": None,
        "default_portrait": "neutral",
        "bio": "Likes music and quiet places.",
        "languages": ["Telugu"],
        "interests": ["Music"],
    }

    request_response = client.post(
        "/api/v1/users/friend-requests/",
        {"receiver_id": str(target.pk)},
        format="json",
    )
    request_id = UUID(request_response.data["id"])
    cancel_response = client.delete(
        f"/api/v1/users/friend-requests/{request_id}/cancel/"
    )

    assert request_response.status_code == 201
    assert cancel_response.status_code == 204
    assert (
        FriendRequest.objects.get(pk=request_id).status == FriendRequestStatus.CANCELLED
    )
    assert (
        client.get(
            "/api/v1/users/friend-requests/?direction=outgoing&status=pending"
        ).data
        == []
    )


@pytest.mark.django_db
def test_public_profile_without_optional_profile_or_preferences() -> None:
    viewer = create_role_user("profile-viewer-no-data@example.com", "CLIENT")
    target = create_role_user("profile-target-no-data@example.com", "CREATOR")
    client = APIClient()
    authenticate_as(client, viewer)

    response = client.get(f"/api/v1/users/{target.pk}/profile/")

    assert response.status_code == 200
    assert response.data == {
        "id": str(target.pk),
        "full_name": target.full_name,
        "user_name": target.user_name,
        "display_name": target.full_name,
        "is_deleted": False,
        "profile_photo_url": None,
        "avatar_config": None,
        "default_portrait": None,
        "bio": None,
        "languages": [],
        "interests": [],
    }


@pytest.mark.django_db
def test_shared_portrait_saves_avatar_and_only_exposes_selected_picture() -> None:
    client_user = create_role_user("portrait-client@example.com", "CLIENT")
    creator = create_role_user("portrait-creator@example.com", "CREATOR")
    client = APIClient()
    authenticate_as(client, client_user)
    portrait = "/api/v1/users/me/portrait/"
    options = {"hair": 33, "skin": 7, "outfit": 8, "accessory": 7, "beard": 5}
    photo = "https://res.cloudinary.com/test/image/upload/example.jpg"
    UserProfile.objects.update_or_create(
        user=client_user, defaults={"profile_photo_url": photo}
    )

    response = client.patch(
        portrait,
        {"user_name": "newname", "portrait_mode": "avatar", "avatar_config": options},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["avatar_config"] == {**options, "catalog": "client"}
    assert client.get(portrait).data["photo_url"] == photo

    authenticate_as(client, creator)
    assert client.get(portrait).data["avatar_catalog"] == "creator"
    expanded_options = {
        "hair": 50,
        "skin": 7,
        "outfit": 64,
        "accessory": 9,
        "beard": 16,
        "expression": 32,
    }
    response = client.patch(
        portrait, {"avatar_config": expanded_options}, format="json"
    )
    assert response.status_code == 200
    assert response.data["avatar_config"] == {**expanded_options, "catalog": "creator"}
    public = client.get(f"/api/v1/users/{client_user.pk}/profile/")
    assert public.data["user_name"] == "newname"
    assert public.data["profile_photo_url"] is None
    assert public.data["avatar_config"] == {**options, "catalog": "client"}


@pytest.mark.django_db
def test_portrait_reads_and_updates_have_separate_rate_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        {"profile_portrait_read": "2/min", "profile_portrait_write": "1/hour"},
    )
    user = create_role_user("portrait-throttle@example.com", "CLIENT")
    client = APIClient()
    authenticate_as(client, user)
    portrait = "/api/v1/users/me/portrait/"

    assert client.get(portrait).status_code == 200
    assert (
        client.patch(portrait, {"portrait_mode": "default"}, format="json").status_code
        == 200
    )
    assert (
        client.patch(portrait, {"portrait_mode": "default"}, format="json").status_code
        == 429
    )
    assert client.get(portrait).status_code == 200
    assert client.get(portrait).status_code == 429


@pytest.mark.django_db
def test_jonna_avatar_is_shared_with_its_seed_and_choices() -> None:
    user = create_role_user("jonna-client@example.com", "CLIENT")
    viewer = create_role_user("jonna-creator@example.com", "CREATOR")
    client = APIClient()
    authenticate_as(client, user)
    portrait = "/api/v1/users/me/portrait/"
    jonna = {
        "style": "jonna",
        "seed": "  KANYA  ",
        "choices": {"hair": "afro", "earrings": "hoop", "facialHair": "none"},
    }

    response = client.patch(
        portrait, {"portrait_mode": "avatar", "avatar_config": jonna}, format="json"
    )
    assert response.status_code == 200
    assert response.data["avatar_config"] == {**jonna, "catalog": "client"}
    invalid = {**jonna, "choices": {"hair": "unknown"}}
    assert (
        client.patch(portrait, {"avatar_config": invalid}, format="json").status_code
        == 400
    )

    authenticate_as(client, viewer)
    response = client.get(f"/api/v1/users/{user.pk}/profile/")
    assert response.data["avatar_config"] == {**jonna, "catalog": "client"}


@pytest.mark.django_db
def test_photo_upload_and_removal_updates_the_shared_profile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from django.core.files.uploadedfile import SimpleUploadedFile

    user = create_role_user("portrait-photo@example.com", "CLIENT")
    client = APIClient()
    authenticate_as(client, user)
    portrait = "/api/v1/users/me/portrait/"
    url = "https://res.cloudinary.com/test/image/upload/new.jpg"

    def upload_photo(_user_id: object, _photo: object) -> tuple[str, str]:
        return url, "asset"

    monkeypatch.setattr(
        "apps.users.views.portrait_view.upload_profile_photo", upload_photo
    )

    response = client.patch(
        portrait,
        {
            "portrait_mode": "photo",
            "photo": SimpleUploadedFile("profile.jpg", b"mock-jpeg", "image/jpeg"),
        },
        format="multipart",
    )
    assert response.status_code == 200
    assert response.data["photo_url"] == url
    assert response.data["portrait_mode"] == "photo"
    removed = client.patch(portrait, {"remove_photo": True}, format="json")
    assert removed.status_code == 200
    assert removed.data["portrait_mode"] == "default"
    assert removed.data["photo_url"] is None
