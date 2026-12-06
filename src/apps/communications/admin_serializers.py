from rest_framework import serializers

from apps.communications.models import CommunicationCapability


class ProviderConfigSerializer(serializers.Serializer[dict[str, object]]):
    app_identifier = serializers.RegexField(r"^[a-fA-F0-9]{32}$")
    secret_reference = serializers.ChoiceField(
        choices=["AGORA_APP_CERTIFICATE"], default="AGORA_APP_CERTIFICATE"
    )
    is_active = serializers.BooleanField(default=True)


class DailyProviderConfigSerializer(serializers.Serializer[dict[str, object]]):
    domain = serializers.RegexField(
        r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,253}[A-Za-z0-9])?$",
        required=False,
    )
    secret_reference = serializers.ChoiceField(
        choices=["DAILY_API_KEY"], default="DAILY_API_KEY"
    )
    is_active = serializers.BooleanField(default=True)


class ProviderRouteSerializer(serializers.Serializer[dict[str, object]]):
    provider_code = serializers.ChoiceField(choices=["agora", "daily"])
    is_enabled = serializers.BooleanField(default=True)


class ProviderCapabilitySerializer(serializers.Serializer[dict[str, object]]):
    capability = serializers.ChoiceField(choices=CommunicationCapability.choices)


class ProviderConfigResponseSerializer(serializers.Serializer[dict[str, object]]):
    app_identifier = serializers.CharField(allow_null=True)
    secret_reference = serializers.CharField(allow_null=True)
    secret_configured = serializers.BooleanField()
    is_active = serializers.BooleanField()


class ProviderRouteResponseSerializer(serializers.Serializer[dict[str, object]]):
    capability = serializers.CharField()
    provider_code = serializers.CharField()
    environment = serializers.CharField()
    is_enabled = serializers.BooleanField()


class ProviderSummarySerializer(serializers.Serializer[dict[str, object]]):
    code = serializers.CharField()
    name = serializers.CharField()
    is_active = serializers.BooleanField()
    config = ProviderConfigResponseSerializer(allow_null=True)


class AdminProviderListResponseSerializer(serializers.Serializer[dict[str, object]]):
    environment = serializers.CharField()
    providers = ProviderSummarySerializer(many=True)
    routes = ProviderRouteResponseSerializer(many=True)
