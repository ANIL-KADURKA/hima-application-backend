from unittest.mock import patch

import pytest
from django.contrib.auth.hashers import check_password, make_password
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.authentication.models import AdminCredential, UserSession
from apps.authentication.utils.admin_throttle import ATTEMPT_LIMIT
from apps.users.models import UserRole

LOGIN = "/api/v1/auth/admin/login/"
SESSION = "/api/v1/auth/admin/session/"
PASSWORD = "an admin test passphrase"


@pytest.mark.django_db
def test_admin_login_requires_seeded_credentials_and_current_role() -> None:
    client = APIClient()
    data = {"username": "Kanya.Admin", "password": PASSWORD, "device_id": "browser"}
    assert client.post(LOGIN, data, format="json").status_code == 401
    assert not UserSession.objects.exists()

    with patch(
        "apps.authentication.utils.admin_passwords.getpass", return_value=PASSWORD
    ):
        call_command("seed_admin", username="kanya.admin", verbosity=0)
    credential = AdminCredential.objects.get(username="kanya.admin")
    assert credential.password_hash != PASSWORD
    assert check_password(PASSWORD, credential.password_hash)

    assert (
        client.post(LOGIN, {**data, "password": "wrong"}, format="json").status_code
        == 401
    )
    response = client.post(LOGIN, data, format="json")
    assert response.status_code == 200
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access_token']}")
    assert client.get(SESSION).data["username"] == "kanya.admin"

    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get(SESSION).status_code == 401

    response = client.post(LOGIN, data, format="json")
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access_token']}")
    UserRole.objects.filter(user_id=credential.user_id).delete()
    assert client.get(SESSION).status_code == 403
    assert client.post(LOGIN, data, format="json").status_code == 401


@pytest.mark.django_db
def test_password_reset_revokes_admin_sessions_and_refresh_tokens() -> None:
    with patch(
        "apps.users.management.commands.seed_admin.prompt_password_hash",
        return_value=make_password(PASSWORD),
    ):
        call_command("seed_admin", username="reset-admin", verbosity=0)
    client = APIClient()
    data = {"username": "reset-admin", "password": PASSWORD, "device_id": "browser"}
    session = client.post(LOGIN, data, format="json")
    assert session.status_code == 200

    new_password = "the replacement passphrase"
    with patch(
        "apps.authentication.utils.admin_passwords.getpass", return_value=new_password
    ):
        call_command("reset_admin_password", username="RESET-ADMIN", verbosity=0)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {session.data['access_token']}")
    assert client.get(SESSION).status_code == 401
    assert client.post(
        "/api/v1/auth/refresh/",
        {"refresh_token": session.data["refresh_token"]},
        format="json",
    ).status_code in {401, 403}
    assert client.post(LOGIN, data, format="json").status_code == 401
    assert (
        client.post(
            LOGIN, {**data, "password": new_password}, format="json"
        ).status_code
        == 200
    )


@pytest.mark.django_db
def test_admin_login_throttles_repeated_attempts_for_the_same_username() -> None:
    client = APIClient()
    data = {"username": "missing-admin", "password": "wrong", "device_id": "browser"}
    for _ in range(ATTEMPT_LIMIT):
        assert client.post(LOGIN, data, format="json").status_code == 401
    assert (
        client.post(
            LOGIN, {**data, "username": "MISSING-ADMIN"}, format="json"
        ).status_code
        == 429
    )
