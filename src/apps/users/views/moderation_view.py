from typing import cast
from uuid import UUID

from django.core.paginator import Paginator
from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import (
    AuthenticationFailed,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.communications.models import ConversationParticipant, Message
from apps.users.models import (
    AbuseReport,
    AccountStatus,
    ModerationDecision,
    ReportAction,
    ReportReason,
    User,
)
from apps.users.permissions import (
    CanManageUsers,
    CanUseChat,
    CanUseSocialFeatures,
    IsAdminUser,
)
from apps.users.services.impl.admin_users_service_impl import AdminUsersService


class ReportSubmission(serializers.Serializer[dict[str, object]]):
    target_type = serializers.ChoiceField(choices=("profile", "message"))
    target_id = serializers.UUIDField()
    reason = serializers.ChoiceField(choices=ReportReason.choices)
    details = serializers.CharField(max_length=1500, allow_blank=True, default="")
    submission_id = serializers.UUIDField()


class ReviewSubmission(serializers.Serializer[dict[str, object]]):
    action = serializers.ChoiceField(choices=ReportAction.choices)
    reason = serializers.CharField(max_length=1500)
    warning_details = serializers.CharField(
        max_length=1500, allow_blank=True, default=""
    )

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs["action"] == ReportAction.WARN and not attrs["warning_details"]:
            raise serializers.ValidationError(
                {"warning_details": "Explain the warning to the user."}
            )
        return attrs


def account(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Sign in to continue.")
    return request.user


class ReportView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, CanUseSocialFeatures]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "moderation_reports"

    def post(self, request: Request) -> Response:
        reporter = account(request)
        serializer = ReportSubmission(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        submission_id = cast("UUID", data["submission_id"])
        existing = AbuseReport.objects.filter(
            reporter=reporter, submission_id=submission_id
        ).first()
        if existing is not None:
            return Response({"id": existing.pk}, status=200)
        target_id = cast("UUID", data["target_id"])
        message = None
        target: User | None
        evidence = ""
        if data["target_type"] == "message":
            if not CanUseChat().has_permission(request, self):
                raise PermissionDenied("Chat access is required.")
            message = (
                Message.objects.select_related("sender")
                .filter(pk=target_id, deleted_at__isnull=True)
                .first()
            )
            membership = (
                ConversationParticipant.objects.filter(
                    conversation=message.conversation, user=reporter, is_active=True
                ).first()
                if message is not None
                else None
            )
            if (
                message is None
                or membership is None
                or any(
                    cutoff is not None and message.sent_at <= cutoff
                    for cutoff in (
                        membership.chat_cleared_at,
                        membership.chat_deleted_at,
                    )
                )
            ):
                raise NotFound("Message not found.")
            target = message.sender
            evidence = (message.message_text or message.message_type)[:4000]
        else:
            target = User.objects.filter(
                pk=target_id, account_status=AccountStatus.ACTIVE
            ).first()
        if target is None:
            raise NotFound("Profile not found.")
        if target.pk == reporter.pk:
            raise ValidationError(
                {"target_id": "You cannot report your own account or message."}
            )
        report, created = AbuseReport.objects.get_or_create(
            reporter=reporter,
            submission_id=submission_id,
            defaults={
                "target": target,
                "target_type": data["target_type"],
                "message": message,
                "evidence": evidence,
                "reason": data["reason"],
                "details": data["details"],
            },
        )
        return Response({"id": report.pk}, status=201 if created else 200)


class MyWarningsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        warnings = ModerationDecision.objects.filter(
            report__target=account(request), action=ReportAction.WARN
        ).order_by("-created_at", "-pk")
        return Response(
            [
                {
                    "id": warning.pk,
                    "reason": ReportReason(warning.report.reason).label,
                    "details": warning.warning_details,
                    "created_at": warning.created_at,
                }
                for warning in warnings.select_related("report")[:100]
            ]
        )


def _name(user: User | None) -> str:
    if user is None:
        return "Deleted account"
    return user.full_name or user.user_name or str(user.pk)


def _reviewer_name(user: User | None) -> str:
    if user is None:
        return "Former administrator"
    credential = getattr(user, "admin_credential", None)
    return (
        user.full_name
        or (credential.username if credential else None)
        or user.user_name
        or "Administrator"
    )


def _report_data(report: AbuseReport) -> dict[str, object]:
    decision = getattr(report, "decision", None)
    return {
        "id": report.pk,
        "reporter": _name(report.reporter),
        "target": _name(report.target),
        "target_type": report.target_type,
        "evidence": report.evidence,
        "reason": ReportReason(report.reason).label,
        "details": report.details,
        "created_at": report.created_at,
        "decision": {
            "action": decision.action,
            "admin": _reviewer_name(decision.admin),
            "reason": decision.reason,
            "warning_details": decision.warning_details,
            "created_at": decision.created_at,
        }
        if decision
        else None,
    }


class AdminReportsView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    def get(self, request: Request) -> Response:
        closed = request.query_params.get("status") == "reviewed"
        reports = AbuseReport.objects.filter(
            decision__isnull=not closed
        ).select_related("reporter", "target", "decision__admin__admin_credential")
        paginator = Paginator(reports, 20)
        page = paginator.get_page(request.query_params.get("page"))
        return Response(
            {
                "results": [_report_data(report) for report in page.object_list],
                "page": page.number,
                "total_pages": paginator.num_pages,
                "count": paginator.count,
            }
        )


class AdminReportReviewView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser, CanManageUsers]

    @transaction.atomic
    def post(self, request: Request, report_id: UUID) -> Response:
        admin = account(request)
        serializer = ReviewSubmission(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        report = AbuseReport.objects.select_for_update().filter(pk=report_id).first()
        if report is None:
            raise NotFound("Report not found.")
        if not ModerationDecision.objects.filter(report=report).exists():
            if data["action"] == ReportAction.SUSPEND:
                target = User.objects.select_for_update().get(pk=report.target.pk)
                if target.deleted_at is not None:
                    raise ValidationError(
                        {"action": "A deleted account cannot be suspended."}
                    )
                if target.account_status != AccountStatus.SUSPENDED:
                    AdminUsersService().change_status(
                        admin, target.pk, "suspend", "report_review"
                    )
            ModerationDecision.objects.create(
                report=report,
                admin=admin,
                action=data["action"],
                reason=data["reason"],
                warning_details=data["warning_details"]
                if data["action"] == ReportAction.WARN
                else "",
            )
        return Response(_report_data(report))
