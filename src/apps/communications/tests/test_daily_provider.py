from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import cast

import httpx
import pytest
from django.test import override_settings
from rest_framework.exceptions import AuthenticationFailed

from apps.communications.services.errors import DailyRateLimitError
from apps.communications.services.impl.daily_provider_impl import DailyProvider
from apps.communications.services.impl.daily_webhook_service import (
    verify_daily_signature,
)


class FakeResponse:
    def __init__(self, status_code: int, body: dict[str, object]) -> None:
        self.status_code = status_code
        self.content = json.dumps(body).encode()
        self._body = body

    def json(self) -> object:
        return self._body


class FakeClient:
    def __init__(
        self,
        responses: list[FakeResponse],
        requests: list[dict[str, object]],
    ) -> None:
        self._responses = responses
        self._requests = requests

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> None:
        del args

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json: dict[str, object] | None = None,
    ) -> FakeResponse:
        self._requests.append(
            {"method": method, "url": url, "headers": headers, "json": json}
        )
        return self._responses.pop(0)


@override_settings(
    DAILY_API_BASE_URL="https://api.daily.co/v1",
    DAILY_HTTP_TIMEOUT_SECONDS=3,
    DAILY_MEETING_TOKEN_TTL_SECONDS=300,
)
def test_daily_creates_private_room_and_room_bound_audience_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[dict[str, object]] = []
    responses = [
        FakeResponse(
            200,
            {"name": "room-1", "url": "https://kanya.daily.co/room-1"},
        ),
        FakeResponse(200, {"token": "meeting-token"}),
        FakeResponse(200, {"token": "host-token"}),
    ]

    def make_client(timeout: float | httpx.Timeout | None = None) -> FakeClient:
        del timeout
        return FakeClient(responses, requests)

    monkeypatch.setattr(
        httpx,
        "Client",
        make_client,
    )
    provider = DailyProvider()
    expires_at = datetime.now(UTC) + timedelta(minutes=10)

    room = provider.create_room(
        app_id="kanya.daily.co",
        secret="daily-api-key",
        room_name="room-1",
        expires_at=expires_at,
        max_participants=20,
    )
    token = provider.create_meeting_token(
        app_id="kanya.daily.co",
        secret="daily-api-key",
        room_name=room.external_room_id,
        account="user-1",
        display_name="Guest",
        role="audience",
        media_type="video",
        can_publish=False,
        expires_at=expires_at,
    )
    host_token = provider.create_meeting_token(
        app_id="kanya.daily.co",
        secret="daily-api-key",
        room_name=room.external_room_id,
        account="host-1",
        display_name="Host",
        role="host",
        media_type="video",
        can_publish=True,
        expires_at=expires_at,
    )

    assert room.room_url == "https://kanya.daily.co/room-1"
    assert token == "meeting-token"
    assert host_token == "host-token"
    room_request = cast("dict[str, object]", requests[0]["json"])
    room_properties = cast("dict[str, object]", room_request["properties"])
    assert room_request["privacy"] == "private"
    assert room_properties["start_audio_off"] is True
    assert room_properties["start_video_off"] is True
    assert room_properties["enable_chat"] is False
    assert room_properties["enable_recording"] == []
    token_request = cast("dict[str, object]", requests[1]["json"])
    token_properties = cast("dict[str, object]", token_request["properties"])
    permissions = cast("dict[str, object]", token_properties["permissions"])
    assert token_properties["room_name"] == "room-1"
    assert token_properties["is_owner"] is False
    assert permissions["canSend"] == []
    assert permissions["canReceive"] == {"base": True}
    host_request = cast("dict[str, object]", requests[2]["json"])
    host_properties = cast("dict[str, object]", host_request["properties"])
    host_permissions = cast("dict[str, object]", host_properties["permissions"])
    assert host_properties["is_owner"] is True
    assert host_permissions["canSend"] == ["audio", "video"]
    assert host_permissions["canAdmin"] is True
    assert requests[0]["headers"] == {
        "Authorization": "Bearer daily-api-key",
        "Content-Type": "application/json",
    }


@override_settings(
    DAILY_API_BASE_URL="https://api.daily.co/v1",
    DAILY_HTTP_TIMEOUT_SECONDS=3,
)
def test_daily_rate_limit_is_reported_without_provider_response_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = [FakeResponse(429, {"message": "sensitive provider response"})]

    def make_client(timeout: float | httpx.Timeout | None = None) -> FakeClient:
        del timeout
        return FakeClient(responses, [])

    monkeypatch.setattr(
        httpx,
        "Client",
        make_client,
    )

    with pytest.raises(DailyRateLimitError) as error:
        DailyProvider().create_room(
            app_id="kanya.daily.co",
            secret="daily-api-key",
            room_name="room-2",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
            max_participants=20,
        )

    assert "sensitive provider response" not in str(error.value)


@override_settings(DAILY_WEBHOOK_TOLERANCE_SECONDS=300)
def test_daily_webhook_signature_is_verified_and_replay_limited() -> None:
    secret = base64.b64encode(b"daily-webhook-secret").decode()
    timestamp = "1700000000"
    payload: dict[str, object] = {
        "id": "event-1",
        "type": "meeting.started",
        "payload": {"room": "room-1"},
    }
    signed_body = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    signature = base64.b64encode(
        hmac.new(
            base64.b64decode(secret),
            f"{timestamp}.{signed_body}".encode(),
            hashlib.sha256,
        ).digest()
    ).decode()

    verify_daily_signature(
        payload=payload,
        signature=signature,
        timestamp=timestamp,
        secret=secret,
        now=1_700_000_000,
    )
    with pytest.raises(AuthenticationFailed):
        verify_daily_signature(
            payload=payload,
            signature=signature,
            timestamp=timestamp,
            secret=secret,
            now=1_700_000_301,
        )
