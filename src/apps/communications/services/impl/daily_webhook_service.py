from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from typing import TypeGuard
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed, ValidationError

from apps.communications.models import (
    CallEvent,
    CallParticipant,
    CallSession,
    CallStatus,
    CommunicationCallProviderSession,
    CommunicationProvider,
    CommunicationProviderEvent,
    LiveStreamParticipant,
    LiveStreamParticipantRole,
    LiveStreamProviderSession,
    LiveStreamSession,
    LiveStreamStatus,
    ProviderEventStatus,
)
from apps.communications.services.errors import CommunicationProviderUnavailable
from apps.payments.referrals import settle_call_referrals


def _is_json_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def verify_daily_signature(
    *,
    payload: dict[str, object],
    signature: str,
    timestamp: str,
    secret: str,
    now: float | None = None,
) -> None:
    if not secret:
        raise CommunicationProviderUnavailable(
            "Daily webhook verification is not configured."
        )
    try:
        timestamp_value = int(timestamp)
        key = base64.b64decode(secret, validate=True)
    except (ValueError, TypeError) as exc:
        raise AuthenticationFailed("Invalid Daily webhook signature.") from exc
    current_time = time.time() if now is None else now
    if abs(current_time - timestamp_value) > settings.DAILY_WEBHOOK_TOLERANCE_SECONDS:
        raise AuthenticationFailed(
            "Daily webhook timestamp is outside the allowed window."
        )

    signed_body = json.dumps(
        payload,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    message = f"{timestamp}.{signed_body}".encode()
    expected_signature = base64.b64encode(
        hmac.new(key, message, hashlib.sha256).digest()
    ).decode("ascii")
    if not hmac.compare_digest(expected_signature, signature):
        raise AuthenticationFailed("Invalid Daily webhook signature.")


class DailyWebhookService:
    def receive(self, payload: dict[str, object]) -> bool:
        if payload == {"test": "test"}:
            return True
        event_id = payload.get("id")
        event_type = payload.get("type")
        event_payload = payload.get("payload")
        if (
            not isinstance(event_id, str)
            or not event_id
            or not isinstance(event_type, str)
            or not _is_json_object(event_payload)
        ):
            raise ValidationError("Daily webhook event has an invalid shape.")

        provider = CommunicationProvider.objects.filter(
            code="daily",
            is_active=True,
        ).first()
        if provider is None:
            raise CommunicationProviderUnavailable(
                "The Daily provider is not configured."
            )
        external_event_id = self._external_event_id(event_type, event_id, event_payload)
        with transaction.atomic():
            event, created = CommunicationProviderEvent.objects.get_or_create(
                provider=provider,
                external_event_id=external_event_id,
                defaults={
                    "event_type": event_type,
                    "payload": payload,
                    "processing_status": ProviderEventStatus.PROCESSING,
                },
            )
            if not created:
                if event.processing_status in {
                    ProviderEventStatus.PROCESSED,
                    ProviderEventStatus.PROCESSING,
                }:
                    return True
                event.processing_status = ProviderEventStatus.PROCESSING
                event.error_message = None
                event.save(update_fields=["processing_status", "error_message"])
        try:
            with transaction.atomic():
                event = CommunicationProviderEvent.objects.select_for_update().get(
                    pk=event.pk
                )
                self._process(provider, event_type, event_payload)
                event.processing_status = ProviderEventStatus.PROCESSED
                event.processed_at = timezone.now()
                event.error_message = None
                event.save(
                    update_fields=[
                        "processing_status",
                        "processed_at",
                        "error_message",
                    ]
                )
        except DatabaseError as exc:
            CommunicationProviderEvent.objects.filter(pk=event.pk).update(
                processing_status=ProviderEventStatus.FAILED,
                error_message=type(exc).__name__,
            )
            raise
        return True

    @staticmethod
    def _external_event_id(
        event_type: str,
        event_id: str,
        payload: dict[str, object],
    ) -> str:
        if event_type in {"participant.joined", "participant.left"}:
            session_id = payload.get("session_id")
            if isinstance(session_id, str) and session_id:
                return f"{event_type}:{session_id}"
        return event_id

    def _process(
        self,
        provider: CommunicationProvider,
        event_type: str,
        payload: dict[str, object],
    ) -> None:
        room = payload.get("room")
        if not isinstance(room, str) or not room:
            return
        call_provider_session = (
            CommunicationCallProviderSession.objects.select_related("call_session")
            .filter(provider=provider, external_channel_id=room)
            .first()
        )
        stream_provider_session = (
            LiveStreamProviderSession.objects.select_related("live_stream_session")
            .filter(provider=provider, external_channel_id=room)
            .first()
        )
        if event_type == "participant.joined":
            self._participant_joined(
                call_provider_session.call_session
                if call_provider_session is not None
                else None,
                stream_provider_session.live_stream_session
                if stream_provider_session is not None
                else None,
                payload,
            )
        elif event_type == "participant.left":
            self._participant_left(
                call_provider_session.call_session
                if call_provider_session is not None
                else None,
                stream_provider_session.live_stream_session
                if stream_provider_session is not None
                else None,
                payload,
            )
        elif event_type == "meeting.started":
            self._meeting_started(
                call_provider_session,
                stream_provider_session,
                payload,
            )
        elif event_type == "meeting.ended":
            self._meeting_ended(
                call_provider_session,
                stream_provider_session,
                payload,
            )

    @staticmethod
    def _user_id(payload: dict[str, object]) -> UUID | None:
        value = payload.get("user_id")
        if not isinstance(value, str):
            return None
        try:
            return UUID(value)
        except ValueError:
            return None

    @staticmethod
    def _event_time(value: object, fallback: datetime | None = None) -> datetime:
        if isinstance(value, int | float):
            try:
                return datetime.fromtimestamp(value, tz=UTC)
            except (OverflowError, OSError, ValueError):
                pass
        return fallback or timezone.now()

    def _participant_joined(
        self,
        call: CallSession | None,
        stream: LiveStreamSession | None,
        payload: dict[str, object],
    ) -> None:
        user_id = self._user_id(payload)
        if user_id is None:
            return
        joined_at = self._event_time(payload.get("joined_at"))
        if call is not None and call.call_status in {
            CallStatus.RINGING,
            CallStatus.ACCEPTED,
        }:
            call_participant = CallParticipant.objects.filter(
                call_session=call,
                user_id=user_id,
            ).first()
            if (
                call_participant is not None
                and call_participant.participant_status != "joined"
            ):
                call_participant.joined_at = joined_at
                call_participant.left_at = None
                call_participant.participant_status = "joined"
                call_participant.save(
                    update_fields=["joined_at", "left_at", "participant_status"]
                )
                call.call_status = CallStatus.ACCEPTED
                call.answered_at = call.answered_at or joined_at
                call.started_at = call.started_at or joined_at
                call.save(update_fields=["call_status", "answered_at", "started_at"])
                CallEvent.objects.create(
                    call_session=call,
                    user_id=user_id,
                    event_type="daily_participant_joined",
                )
        if stream is not None and stream.stream_status in {
            LiveStreamStatus.SCHEDULED,
            LiveStreamStatus.LIVE,
        }:
            stream_participant = LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                user_id=user_id,
                participant_status__in=["invited", "joined"],
            ).first()
            if (
                stream_participant is not None
                and stream_participant.participant_status != "joined"
            ):
                stream_participant.participant_status = "joined"
                stream_participant.joined_at = joined_at
                stream_participant.left_at = None
                stream_participant.save(
                    update_fields=["participant_status", "joined_at", "left_at"]
                )
                self._refresh_viewer_count(stream)

    def _participant_left(
        self,
        call: CallSession | None,
        stream: LiveStreamSession | None,
        payload: dict[str, object],
    ) -> None:
        user_id = self._user_id(payload)
        if user_id is None:
            return
        left_at = self._event_time(payload.get("event_ts"))
        if call is not None:
            call_participant = CallParticipant.objects.filter(
                call_session=call,
                user_id=user_id,
                participant_status="joined",
                left_at__isnull=True,
            ).first()
            if call_participant is not None:
                call_participant.left_at = left_at
                call_participant.participant_status = "left"
                call_participant.save(update_fields=["left_at", "participant_status"])
                CallEvent.objects.create(
                    call_session=call,
                    user_id=user_id,
                    event_type="daily_participant_left",
                )
                if (
                    call.call_mode == "one_to_one"
                    or not CallParticipant.objects.filter(
                        call_session=call,
                        participant_status="joined",
                        left_at__isnull=True,
                    ).exists()
                ):
                    self._end_call(call, left_at)
        if stream is not None:
            stream_participant = LiveStreamParticipant.objects.filter(
                live_stream_session=stream,
                user_id=user_id,
                participant_status="joined",
                left_at__isnull=True,
            ).first()
            if stream_participant is not None:
                stream_participant.left_at = left_at
                stream_participant.participant_status = "left"
                stream_participant.save(update_fields=["left_at", "participant_status"])
                self._refresh_viewer_count(stream)

    @staticmethod
    def _meeting_started(
        call_provider_session: CommunicationCallProviderSession | None,
        stream_provider_session: LiveStreamProviderSession | None,
        payload: dict[str, object],
    ) -> None:
        started_at = DailyWebhookService._event_time(payload.get("start_ts"))
        if call_provider_session is not None:
            call = call_provider_session.call_session
            if call.call_status in {CallStatus.RINGING, CallStatus.ACCEPTED}:
                call.started_at = call.started_at or started_at
                call.answered_at = call.answered_at or started_at
                call.call_status = CallStatus.ACCEPTED
                call.save(update_fields=["started_at", "answered_at", "call_status"])
            call_provider_session.started_at = (
                call_provider_session.started_at or started_at
            )
            call_provider_session.session_status = "active"
            call_provider_session.save(update_fields=["started_at", "session_status"])
        if stream_provider_session is not None:
            stream = stream_provider_session.live_stream_session
            if stream.stream_status == LiveStreamStatus.SCHEDULED:
                stream.stream_status = LiveStreamStatus.LIVE
                stream.started_at = started_at
                stream.save(update_fields=["stream_status", "started_at", "updated_at"])

    @staticmethod
    def _meeting_ended(
        call_provider_session: CommunicationCallProviderSession | None,
        stream_provider_session: LiveStreamProviderSession | None,
        payload: dict[str, object],
    ) -> None:
        ended_at = DailyWebhookService._event_time(payload.get("end_ts"))
        if call_provider_session is not None:
            call = call_provider_session.call_session
            if call.call_status not in {CallStatus.ENDED, CallStatus.CANCELLED}:
                DailyWebhookService._end_call(call, ended_at)
            call_provider_session.ended_at = ended_at
            call_provider_session.session_status = "ended"
            call_provider_session.save(update_fields=["ended_at", "session_status"])
        if stream_provider_session is not None:
            stream = stream_provider_session.live_stream_session
            if stream.stream_status not in {
                LiveStreamStatus.ENDED,
                LiveStreamStatus.CANCELLED,
            }:
                stream.stream_status = LiveStreamStatus.ENDED
                stream.ended_at = ended_at
                stream.viewer_count = 0
                stream.save(
                    update_fields=[
                        "stream_status",
                        "ended_at",
                        "viewer_count",
                        "updated_at",
                    ]
                )
                LiveStreamParticipant.objects.filter(
                    live_stream_session=stream,
                    participant_status="joined",
                ).update(participant_status="left", left_at=ended_at)
            metadata = stream_provider_session.session_metadata or {}
            metadata["ended_at"] = ended_at.isoformat()
            stream_provider_session.session_metadata = metadata
            stream_provider_session.save(
                update_fields=["session_metadata", "updated_at"]
            )

    @staticmethod
    def _end_call(call: CallSession, ended_at: datetime) -> None:
        if call.call_status in {
            CallStatus.ENDED,
            CallStatus.CANCELLED,
            CallStatus.MISSED,
            CallStatus.REJECTED,
            CallStatus.FAILED,
        }:
            return
        call.call_status = (
            CallStatus.MISSED
            if call.call_mode == "one_to_one" and call.answered_at is None
            else CallStatus.ENDED
        )
        call.ended_at = ended_at
        if call.started_at is not None:
            call.duration_seconds = max(
                0, int((ended_at - call.started_at).total_seconds())
            )
        call.end_reason = (
            "no_answer"
            if call.call_status == CallStatus.MISSED
            else "daily_meeting_ended"
        )
        call.save(
            update_fields=[
                "call_status",
                "ended_at",
                "duration_seconds",
                "end_reason",
            ]
        )
        CallParticipant.objects.filter(
            call_session=call,
            left_at__isnull=True,
        ).update(left_at=ended_at, participant_status="left")
        CallEvent.objects.create(
            call_session=call,
            event_type="daily_meeting_ended",
        )
        settle_call_referrals(call)

    @staticmethod
    def _refresh_viewer_count(stream: LiveStreamSession) -> None:
        stream.viewer_count = LiveStreamParticipant.objects.filter(
            live_stream_session=stream,
            participant_role=LiveStreamParticipantRole.AUDIENCE,
            participant_status="joined",
            left_at__isnull=True,
        ).count()
        stream.save(update_fields=["viewer_count", "updated_at"])
