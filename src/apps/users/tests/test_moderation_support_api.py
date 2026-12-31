from typing import TYPE_CHECKING, cast
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.cache import cache
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.authentication.models import AdminCredential
from apps.authentication.services.errors import SuspendedAccount
from apps.communications.daos.impl.django_communications_dao import (
    DjangoCommunicationsDAO,
)
from apps.communications.models import ConversationType
from apps.users.models import (
    AbuseReport,
    AccountStatus,
    ModerationDecision,
    Role,
    User,
    UserRole,
)
from apps.users.services.impl.admin_users_service_impl import AdminUsersService

if TYPE_CHECKING:
    from django.contrib.auth.base_user import AbstractBaseUser

REPORTS = "/api/v1/users/reports/"
REVIEW = "/api/v1/admin/reports/"
WARNINGS = "/api/v1/users/me/warnings/"
SUPPORT = "/api/v1/users/me/support/"
ADMIN_SUPPORT = "/api/v1/admin/support/"


@pytest.fixture(autouse=True)
def clear_throttles() -> None:
    cache.clear()


def actor(label: str, role: str = "CLIENT") -> tuple[User, APIClient]:
    user = User.create_user(email=f"{label}@example.com", full_name=label)
    UserRole.objects.create(user=user, role=Role.objects.get(code=role))
    api = APIClient()
    api.force_authenticate(user=cast("AbstractBaseUser", user))
    return user, api


def report(api: APIClient, target_id: str, target_type: str = "profile") -> Response:
    return api.post(
        REPORTS,
        {
            "target_type": target_type,
            "target_id": target_id,
            "reason": "harassment",
            "details": "User-submitted details",
            "submission_id": str(uuid4()),
        },
        format="json",
    )


@pytest.mark.django_db
def test_message_report_review_and_private_warning() -> None:
    reporter, api = actor("reporter")
    target, target_api = actor("reported-creator", "CREATOR")
    _, outsider_api = actor("outsider")
    _, admin = actor("administrator", "ADMIN")

    dao = DjangoCommunicationsDAO()
    thread = dao.create_conversation(
        reporter, [target.pk], ConversationType.ONE_TO_ONE, None
    )
    message = dao.create_message(
        target, thread.pk, {"message_text": "Message for review"}
    )

    assert report(outsider_api, str(message.pk), "message").status_code == 404
    assert report(target_api, str(message.pk), "message").status_code == 400
    assert api.get(REVIEW).status_code == 403
    submitted = report(api, str(message.pk), "message")
    assert submitted.status_code == 201
    assert target_api.get(WARNINGS).data == []
    assert admin.get(REVIEW).data["results"][0]["evidence"] == "Message for review"

    path = f"{REVIEW}{submitted.data['id']}/review/"
    data = {
        "action": "warn",
        "reason": "Private internal reason",
        "warning_details": "Please follow the guidelines.",
    }
    for _ in range(2):
        assert admin.post(path, data, format="json").status_code == 200
    assert ModerationDecision.objects.count() == 1
    reviewed = admin.get(REVIEW, {"status": "reviewed"}).data["results"][0]
    assert reviewed["decision"]["admin"] == "administrator"
    assert reviewed["decision"]["reason"] == "Private internal reason"

    warning = target_api.get(WARNINGS).data[0]
    assert set(warning) == {"id", "reason", "details", "created_at"}
    assert warning["reason"] == "Harassment"
    assert warning["details"] == "Please follow the guidelines."
    assert api.get(WARNINGS).data == []
    target.refresh_from_db()
    assert target.is_active


@pytest.mark.django_db
def test_profile_report_suspension_reuses_account_state() -> None:
    _, api = actor("reporter")
    target, _ = actor("reported-client")
    _, admin = actor("administrator", "ADMIN")
    submitted = report(api, str(target.pk))
    assert submitted.status_code == 201
    path = f"{REVIEW}{submitted.data['id']}/review/"
    response = admin.post(
        path, {"action": "suspend", "reason": "Confirmed abuse"}, format="json"
    )
    assert response.status_code == 200
    target.refresh_from_db()
    assert target.account_status == AccountStatus.SUSPENDED
    assert ModerationDecision.objects.get().action == "suspend"


@pytest.mark.django_db
def test_suspended_support_access_is_verified_private_and_scoped() -> None:
    user, _ = actor("suspended-user")
    _, other_api = actor("other-user")
    admin_user, admin = actor("administrator", "ADMIN")
    service = AdminUsersService()
    service.change_status(admin_user, user.pk, "suspend", "confirmed")
    user.refresh_from_db()

    suspended = APIClient()
    with patch(
        "apps.authentication.views.authentication_view._authentication_service"
    ) as factory:
        factory.return_value.sign_in.side_effect = SuspendedAccount(user)
        response = suspended.post(
            "/api/v1/auth/firebase/",
            {
                "id_token": "verified-provider-token",
                "device_id": "device-1",
            },
            format="json",
        )
    assert response.status_code == 403
    token = response.data["error"]["details"]["support_token"]
    suspended.credentials(HTTP_AUTHORIZATION=f"Support {token}")
    assert suspended.get(WARNINGS).status_code == 401
    assert suspended.get("/api/v1/payments/wallet/").status_code == 401
    assert suspended.get(ADMIN_SUPPORT).status_code == 401

    payload = {
        "subject": "My account",
        "body": "Please review.",
        "submission_id": str(uuid4()),
    }
    created = suspended.post(SUPPORT, payload, format="json")
    assert created.status_code == 201
    assert (
        suspended.post(SUPPORT, payload, format="json").data["id"] == created.data["id"]
    )
    assert len(suspended.get(SUPPORT).data) == 1
    ticket_id = created.data["id"]
    user_path = f"{SUPPORT}{ticket_id}/"
    staff_path = f"{ADMIN_SUPPORT}{ticket_id}/"
    assert other_api.get(user_path).status_code == 404
    assert admin.get(ADMIN_SUPPORT).data[0]["id"] == ticket_id
    reply = {"body": "We reviewed your request.", "submission_id": str(uuid4())}
    for _ in range(2):
        assert admin.post(staff_path, reply, format="json").status_code == 200
    replies = suspended.get(user_path).data["replies"]
    assert len(replies) == 2 and replies[-1]["from_staff"]
    assert (
        suspended.post(
            user_path, {"body": "Thanks.", "submission_id": str(uuid4())}, format="json"
        ).status_code
        == 200
    )
    assert not any("author" in item for item in replies)
    assert admin.patch(staff_path, {"resolved": True}, format="json").status_code == 200
    assert suspended.get(user_path).data["resolved"]
    assert (
        suspended.post(
            user_path,
            {"body": "New reply", "submission_id": str(uuid4())},
            format="json",
        ).status_code
        == 400
    )

    service.change_status(admin_user, user.pk, "restore", "reviewed")
    assert suspended.get(SUPPORT).status_code == 401


@pytest.mark.django_db
def test_admin_reports_paginate_and_use_admin_username_when_name_is_blank() -> None:
    reporter, _ = actor("page-reporter")
    target, _ = actor("page-target")
    administrator, admin = actor("page-administrator", "ADMIN")
    User.objects.filter(pk=administrator.pk).update(full_name=None, user_name=None)
    administrator.refresh_from_db()
    AdminCredential.objects.create(
        user=administrator, username="kanya-reviewer", password_hash="!"
    )
    AbuseReport.objects.bulk_create(
        [
            AbuseReport(
                reporter=reporter,
                target=target,
                target_type="profile",
                reason="other",
                submission_id=uuid4(),
            )
            for _ in range(21)
        ]
    )
    first = admin.get(REVIEW, {"page": "1"}).data
    second = admin.get(REVIEW, {"page": "2"}).data
    assert first["count"] == 21 and first["total_pages"] == 2
    assert len(first["results"]) == 20 and len(second["results"]) == 1

    path = f"{REVIEW}{second['results'][0]['id']}/review/"
    response = admin.post(
        path, {"action": "dismiss", "reason": "Reviewed"}, format="json"
    )
    assert response.status_code == 200
    assert response.data["decision"]["admin"] == "kanya-reviewer"
    assert admin.get(REVIEW, {"page": "2"}).data["page"] == 1
    reviewed = admin.get(REVIEW, {"status": "reviewed", "page": "1"}).data
    assert reviewed["results"][0]["decision"]["admin"] == "kanya-reviewer"
