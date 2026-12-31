from typing import cast
from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.authentication.support_authentication import SupportTokenAuthentication
from apps.users.models import SupportReply, SupportTicket, User
from apps.users.permissions import CanManageUsers, IsAdminUser
from apps.users.views.moderation_view import account


class SupportMessageSubmission(serializers.Serializer[dict[str, object]]):
    body = serializers.CharField(max_length=3000)
    submission_id = serializers.UUIDField()


class SupportTicketSubmission(SupportMessageSubmission):
    subject = serializers.CharField(max_length=120)


class SupportStatusSubmission(serializers.Serializer[dict[str, object]]):
    resolved = serializers.BooleanField()


def _tickets(user: User, *, staff: bool) -> QuerySet[SupportTicket]:
    return (
        SupportTicket.objects.all()
        if staff
        else SupportTicket.objects.filter(user=user)
    )


def _ticket_data(
    ticket: SupportTicket, *, detail: bool = False, staff: bool = False
) -> dict[str, object]:
    data: dict[str, object] = {
        "id": ticket.pk,
        "subject": ticket.subject,
        "updated_at": ticket.updated_at,
        "resolved": ticket.closed_at is not None,
    }
    if staff:
        data["account"] = (
            ticket.user.full_name or ticket.user.email or str(ticket.user.pk)
        )
    if detail:
        data["replies"] = [
            {
                "id": reply.pk,
                "body": reply.body,
                "from_staff": reply.from_staff,
                "created_at": reply.created_at,
            }
            for reply in SupportReply.objects.filter(ticket=ticket)
        ]
    return data


class SupportTicketsView(APIView):
    authentication_classes = [SessionTokenAuthentication, SupportTokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "support_requests"

    def get(self, request: Request) -> Response:
        return Response(
            [
                _ticket_data(ticket)
                for ticket in _tickets(account(request), staff=False)[:100]
            ]
        )

    @transaction.atomic
    def post(self, request: Request) -> Response:
        user = account(request)
        serializer = SupportTicketSubmission(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        submission_id = cast("UUID", data["submission_id"])
        ticket, created = SupportTicket.objects.get_or_create(
            user=user,
            submission_id=submission_id,
            defaults={"subject": data["subject"]},
        )
        if created:
            SupportReply.objects.create(
                ticket=ticket,
                author=user,
                body=data["body"],
                submission_id=submission_id,
            )
        return Response(
            _ticket_data(ticket, detail=True), status=201 if created else 200
        )


class SupportTicketView(APIView):
    authentication_classes = [SessionTokenAuthentication, SupportTokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "support_requests"
    staff = False

    def _ticket(
        self, request: Request, ticket_id: UUID, *, lock: bool = False
    ) -> SupportTicket:
        tickets = _tickets(account(request), staff=self.staff)
        if lock:
            tickets = tickets.select_for_update()
        ticket = tickets.filter(pk=ticket_id).first()
        if ticket is None:
            raise NotFound("Support request not found.")
        return ticket

    def get(self, request: Request, ticket_id: UUID) -> Response:
        return Response(
            _ticket_data(
                self._ticket(request, ticket_id), detail=True, staff=self.staff
            )
        )

    @transaction.atomic
    def post(self, request: Request, ticket_id: UUID) -> Response:
        user = account(request)
        serializer = SupportMessageSubmission(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        ticket = self._ticket(request, ticket_id, lock=True)
        submission_id = cast("UUID", data["submission_id"])
        if not SupportReply.objects.filter(
            ticket=ticket, author=user, submission_id=submission_id
        ).exists():
            if ticket.closed_at is not None:
                raise ValidationError({"body": "This support request is resolved."})
            SupportReply.objects.create(
                ticket=ticket,
                author=user,
                from_staff=self.staff,
                body=data["body"],
                submission_id=submission_id,
            )
            ticket.save(update_fields=["updated_at"])
        return Response(_ticket_data(ticket, detail=True, staff=self.staff))


class AdminSupportTicketsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    def get(self, request: Request) -> Response:
        resolved = request.query_params.get("status") == "resolved"
        tickets = SupportTicket.objects.filter(
            closed_at__isnull=not resolved
        ).select_related("user")
        return Response([_ticket_data(ticket, staff=True) for ticket in tickets[:100]])


class AdminSupportTicketView(SupportTicketView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]
    staff = True

    @transaction.atomic
    def patch(self, request: Request, ticket_id: UUID) -> Response:
        serializer = SupportStatusSubmission(data=request.data)
        serializer.is_valid(raise_exception=True)
        ticket = self._ticket(request, ticket_id, lock=True)
        ticket.closed_at = (
            timezone.now() if serializer.validated_data["resolved"] else None
        )
        ticket.save(update_fields=["closed_at", "updated_at"])
        return Response(_ticket_data(ticket, detail=True, staff=True))
