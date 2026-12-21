from typing import TYPE_CHECKING, cast
from uuid import UUID

import pytest
from rest_framework.test import APIClient

from apps.users.models import (
    AppLanguage,
    FriendRequest,
    FriendRequestStatus,
    Friendship,
    InterestCategory,
    Role,
    User,
    UserFollow,
    UserPreferences,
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
def test_follow_and_friend_request_lifecycle() -> None:
    sender = create_role_user("sender@example.com", "CLIENT")
    receiver = create_role_user("receiver@example.com", "CREATOR")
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
    language = AppLanguage.objects.create(
        language_code="te",
        language_name="Telugu",
    )
    profile, _ = UserProfile.objects.get_or_create(user=target)
    profile.display_name = "Profile Name"
    profile.profile_photo_url = "https://example.com/avatar.png"
    profile.bio = "Likes music and quiet places."
    profile.interests.add(category)
    profile.save()
    UserPreferences.objects.create(user=target, language=language)

    client = APIClient()
    authenticate_as(client, sender)
    profile_response = client.get(f"/api/v1/users/{target.pk}/profile/")

    assert profile_response.status_code == 200
    assert profile_response.data == {
        "id": str(target.pk),
        "full_name": target.full_name,
        "user_name": target.user_name,
        "display_name": "Profile Name",
        "profile_photo_url": "https://example.com/avatar.png",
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
        "profile_photo_url": None,
        "bio": None,
        "languages": [],
        "interests": [],
    }
