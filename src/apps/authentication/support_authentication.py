from django.core import signing
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from apps.users.models import AccountStatus, User

SUPPORT_TOKEN_TTL = 3600
SALT = "kanya.support-only.v1"


def issue_support_token(user: User) -> str:
    return signing.dumps(
        {"user_id": str(user.pk), "version": user.updated_at.isoformat()}, salt=SALT
    )


class SupportTokenAuthentication(BaseAuthentication):
    """Accept support-only credentials exclusively on the ticket endpoints."""

    def authenticate(self, request: Request) -> tuple[User, object] | None:
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "support":
            return None
        try:
            payload = signing.loads(token, salt=SALT, max_age=SUPPORT_TOKEN_TTL)
        except signing.BadSignature as exc:
            raise AuthenticationFailed(
                "Verify your account again to open support."
            ) from exc
        user = User.objects.filter(
            pk=payload["user_id"], account_status=AccountStatus.SUSPENDED
        ).first()
        if user is None or user.updated_at.isoformat() != payload["version"]:
            raise AuthenticationFailed("Verify your account again to open support.")
        return user, token

    def authenticate_header(self, request: Request) -> str:
        return "Support"
