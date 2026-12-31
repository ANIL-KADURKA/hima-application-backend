from django.conf import settings
from django.db.models import Count, Q, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.payments.models import ReferralAudienceRule, ReferralMilestone, ReferralReward
from apps.payments.referrals import get_referral_code, referral_role
from apps.users.models import AccountStatus, SystemRoleCode, User
from apps.users.permissions import IsAdminUser


class ReferralRuleSerializer(serializers.ModelSerializer[ReferralAudienceRule]):
    role = serializers.ChoiceField(choices=SystemRoleCode.choices)
    invitee_role = serializers.ChoiceField(choices=SystemRoleCode.choices)
    enabled = serializers.BooleanField()
    reward_amount = serializers.IntegerField(min_value=0, max_value=100_000_000)
    milestone = serializers.ChoiceField(choices=ReferralMilestone.choices)
    required_calls = serializers.IntegerField(min_value=1, max_value=1000)
    minimum_call_seconds = serializers.IntegerField(min_value=1, max_value=86400)

    class Meta:  # pyright: ignore[reportIncompatibleVariableOverride]
        model = ReferralAudienceRule
        # The role pair identifies the rule to upsert.
        validators = ()
        fields = [
            "role",
            "invitee_role",
            "enabled",
            "reward_amount",
            "milestone",
            "required_calls",
            "minimum_call_seconds",
        ]

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        if attrs["enabled"] and not attrs["reward_amount"]:
            raise serializers.ValidationError(
                {"reward_amount": "An enabled rule needs a positive reward."}
            )
        if (
            attrs["invitee_role"] == SystemRoleCode.CREATOR
            and attrs["milestone"] == ReferralMilestone.PURCHASE
        ):
            raise serializers.ValidationError(
                {"milestone": "Coin purchase is only available for client invitees."}
            )
        return attrs


class ReferralRewardSerializer(serializers.Serializer[dict[str, object]]):
    id = serializers.UUIDField()
    invitee_role = serializers.CharField(allow_blank=True)
    reward_amount = serializers.IntegerField()
    milestone = serializers.ChoiceField(choices=ReferralMilestone.choices)
    required_calls = serializers.IntegerField()
    minimum_call_seconds = serializers.IntegerField()
    progress = serializers.IntegerField()
    created_at = serializers.DateTimeField()
    paid_at = serializers.DateTimeField(allow_null=True)


class ReferralSummarySerializer(serializers.Serializer[dict[str, object]]):
    rule = ReferralRuleSerializer()
    rules = ReferralRuleSerializer(many=True)
    awaiting_role_count = serializers.IntegerField()
    code = serializers.CharField(allow_null=True)
    share_url = serializers.URLField(allow_null=True)
    pending_count = serializers.IntegerField()
    paid_count = serializers.IntegerField()
    total_earned = serializers.IntegerField()
    referrals = ReferralRewardSerializer(many=True)


class AdminReferralRulesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated, IsAdminUser]

    @extend_schema(responses=ReferralRuleSerializer(many=True), tags=["admin-payments"])
    def get(self, request: Request) -> Response:
        rules = {
            (item.role, item.invitee_role): item
            for item in ReferralAudienceRule.objects.all()
        }
        return Response(
            ReferralRuleSerializer(
                [
                    rules.get((role, invitee_role))
                    or ReferralAudienceRule(role=role, invitee_role=invitee_role)
                    for role in SystemRoleCode.values
                    for invitee_role in SystemRoleCode.values
                ],
                many=True,
            ).data
        )

    @extend_schema(
        request=ReferralRuleSerializer,
        responses=ReferralRuleSerializer,
        tags=["admin-payments"],
    )
    def put(self, request: Request) -> Response:
        serializer = ReferralRuleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        role = data.pop("role")
        invitee_role = data.pop("invitee_role")
        rule, _ = ReferralAudienceRule.objects.update_or_create(
            role=role, invitee_role=invitee_role, defaults=data
        )
        return Response(ReferralRuleSerializer(rule).data)


class ReferralSummaryView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=ReferralSummarySerializer, tags=["payments"])
    def get(self, request: Request) -> Response:
        user = request.user
        if not isinstance(user, User) or not user.is_active:
            raise AuthenticationFailed("Authentication is required.")
        role = referral_role(user)
        if role is None:
            raise PermissionDenied("Referrals are available to clients and creators.")
        stored_rules = {
            rule.invitee_role: rule
            for rule in ReferralAudienceRule.objects.filter(role=role)
        }
        rules = [
            stored_rules.get(invitee_role)
            or ReferralAudienceRule(role=role, invitee_role=invitee_role)
            for invitee_role in SystemRoleCode.values
        ]
        enabled_rule = next((rule for rule in rules if rule.enabled), None)
        invite_rows = ReferralReward.objects.filter(inviter=user, role=role)
        awaiting_role_count = (
            invite_rows.filter(
                activated_at__isnull=True,
                invitee__account_status=AccountStatus.ACTIVE,
            )
            .values("invitee_id")
            .order_by()
            .distinct()
            .count()
        )
        referrals = invite_rows.filter(activated_at__isnull=False)
        counts = referrals.aggregate(
            pending_count=Count("pk", filter=Q(paid_at__isnull=True)),
            paid_count=Count("pk", filter=Q(paid_at__isnull=False)),
            total_earned=Sum(
                "reward_amount", filter=Q(paid_at__isnull=False), default=0
            ),
        )
        return Response(
            ReferralSummarySerializer(
                {
                    "rule": enabled_rule or rules[0],
                    "rules": rules,
                    "awaiting_role_count": awaiting_role_count,
                    "code": get_referral_code(user) if enabled_rule else None,
                    "share_url": settings.REFERRAL_SHARE_URL or None,
                    "referrals": referrals[:100],
                    **counts,
                }
            ).data
        )
