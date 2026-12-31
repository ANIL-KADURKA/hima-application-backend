import uuid

from django.conf import settings
from django.db import models


class ReportReason(models.TextChoices):
    HARASSMENT = "harassment", "Harassment"
    SCAM = "spam_or_scam", "Spam or scam"
    CONTENT = "inappropriate_content", "Inappropriate content"
    IMPERSONATION = "impersonation", "Impersonation"
    OTHER = "other", "Other"


class ReportAction(models.TextChoices):
    DISMISS = "dismiss", "Dismiss"
    WARN = "warn", "Issue warning"
    SUSPEND = "suspend", "Suspend"


class AbuseReport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="filed_reports"
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_reports",
    )
    message = models.ForeignKey(
        "communications.Message", null=True, blank=True, on_delete=models.SET_NULL
    )
    target_type = models.CharField(max_length=10)
    evidence = models.TextField(blank=True)  # noqa: DJ001
    reason = models.CharField(max_length=24, choices=ReportReason.choices)
    details = models.TextField(blank=True)  # noqa: DJ001
    submission_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "submission_id"], name="unique_report_submission"
            )
        ]

    def __str__(self) -> str:
        return str(self.pk)


class ModerationDecision(models.Model):
    report = models.OneToOneField(
        AbuseReport, on_delete=models.CASCADE, related_name="decision"
    )
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    action = models.CharField(max_length=10, choices=ReportAction.choices)
    reason = models.TextField()
    warning_details = models.TextField(blank=True)  # noqa: DJ001
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return str(self.pk)


class SupportTicket(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    subject = models.CharField(max_length=120)
    submission_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "submission_id"],
                name="unique_support_ticket_submission",
            )
        ]

    def __str__(self) -> str:
        return self.subject


class SupportReply(models.Model):
    ticket = models.ForeignKey(
        SupportTicket, on_delete=models.CASCADE, related_name="replies"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL
    )
    from_staff = models.BooleanField(default=False)
    body = models.TextField()
    submission_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "author", "submission_id"],
                name="unique_support_reply_submission",
            )
        ]

    def __str__(self) -> str:
        return str(self.pk)
