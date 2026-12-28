import base64
import hashlib
import hmac
from dataclasses import dataclass
from typing import cast
from uuid import UUID

import httpx
from django.conf import settings

from apps.payments.models import PaymentOrder
from apps.users.models import User


class CashfreeConfigurationError(RuntimeError):
    pass


class CashfreeApiError(RuntimeError):
    pass


@dataclass(frozen=True)
class CashfreeOrder:
    provider_order_id: str
    payment_session_id: str
    status: str


class CashfreeClient:
    def __init__(self) -> None:
        self.environment = str(settings.CASHFREE_ENV)
        self.app_id = str(settings.CASHFREE_APP_ID)
        self.secret_key = str(settings.CASHFREE_SECRET_KEY)
        self.api_version = str(settings.CASHFREE_API_VERSION)
        self.return_url = str(settings.CASHFREE_RETURN_URL)
        configured_webhook_url = str(settings.CASHFREE_WEBHOOK_URL)
        self.webhook_url = configured_webhook_url or self.return_url.replace(
            "/cashfree/return/", "/webhooks/cashfree/"
        )
        self.timeout = float(settings.CASHFREE_HTTP_TIMEOUT_SECONDS)
        self.base_url = (
            "https://sandbox.cashfree.com/pg"
            if self.environment == "sandbox"
            else "https://api.cashfree.com/pg"
        )
        self._validate_configuration()

    def create_order(self, order: PaymentOrder, user: User) -> CashfreeOrder:
        provider_order_id = order.provider_order_id or f"kanya_{order.id.hex}"
        payload: dict[str, object] = {
            "order_id": provider_order_id,
            "order_amount": str(order.amount),
            "order_currency": order.currency,
            "customer_details": {
                "customer_id": str(user.pk),
                "customer_phone": _cashfree_phone(user.phone_number),
                **({"customer_email": user.email} if user.email else {}),
            },
            "order_meta": {
                "return_url": self.return_url,
                "notify_url": self.webhook_url,
            },
            "order_note": f"KANYA call credits - {order.package_name}",
            "order_tags": {"kanya_order_id": str(order.id)},
        }
        response = self._request(
            "POST",
            "/orders",
            json=payload,
            idempotency_key=order.idempotency_key,
        )
        provider_id = response.get("order_id")
        session_id = response.get("payment_session_id")
        order_status = response.get("order_status")
        response_values = (provider_id, session_id, order_status)
        if not all(isinstance(value, str) for value in response_values):
            raise CashfreeApiError("Cashfree returned an invalid order response.")
        return CashfreeOrder(
            provider_order_id=cast("str", provider_id),
            payment_session_id=cast("str", session_id),
            status=cast("str", order_status),
        )

    def get_order(self, provider_order_id: str) -> dict[str, object]:
        return self._request("GET", f"/orders/{provider_order_id}")

    def get_payments(self, provider_order_id: str) -> list[dict[str, object]]:
        response = self._request("GET", f"/orders/{provider_order_id}/payments")
        payments = response.get("items")
        if isinstance(payments, list):
            return [item for item in payments if isinstance(item, dict)]
        raise CashfreeApiError("Cashfree returned an invalid payments response.")

    def verify_webhook(self, raw_body: bytes, signature: str, timestamp: str) -> bool:
        signed_payload = timestamp.encode() + raw_body
        expected = base64.b64encode(
            hmac.new(self.secret_key.encode(), signed_payload, hashlib.sha256).digest()
        ).decode()
        return hmac.compare_digest(expected, signature)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, object] | None = None,
        idempotency_key: UUID | None = None,
    ) -> dict[str, object]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "x-api-version": self.api_version,
            "x-client-id": self.app_id,
            "x-client-secret": self.secret_key,
            **(
                {"x-idempotency-key": str(idempotency_key)}
                if idempotency_key is not None
                else {}
            ),
        }
        try:
            response = httpx.request(
                method,
                f"{self.base_url}{path}",
                headers=headers,
                json=json,
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise CashfreeApiError("Cashfree could not be reached.") from exc
        if not response.is_success:
            raise CashfreeApiError(
                f"Cashfree rejected the request with status {response.status_code}."
            )
        data = response.json()
        if isinstance(data, dict):
            return cast("dict[str, object]", data)
        if isinstance(data, list):
            return {"items": cast("list[object]", data)}
        raise CashfreeApiError("Cashfree returned an invalid response.")

    def _validate_configuration(self) -> None:
        if self.environment not in {"sandbox", "production"}:
            raise CashfreeConfigurationError(
                "CASHFREE_ENV must be sandbox or production."
            )
        if not self.app_id or not self.secret_key:
            raise CashfreeConfigurationError("Cashfree credentials are not configured.")
        if not self.return_url.startswith("https://"):
            raise CashfreeConfigurationError(
                "CASHFREE_RETURN_URL must be a public HTTPS URL."
            )
        if not self.webhook_url.startswith("https://"):
            raise CashfreeConfigurationError(
                "CASHFREE_WEBHOOK_URL must be a public HTTPS URL."
            )


def _cashfree_phone(phone_number: str | None) -> str:
    if not phone_number:
        raise CashfreeConfigurationError(
            "Add a phone number to your profile before purchasing call credits."
        )
    digits = "".join(character for character in phone_number if character.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 10:
        return digits
    raise CashfreeConfigurationError(
        "Enter a valid Indian phone number before payment."
    )
