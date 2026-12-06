from rest_framework.exceptions import APIException


class CommunicationProviderUnavailable(APIException):
    status_code = 503
    default_detail = "The communication provider is not configured."
    default_code = "communication_provider_unavailable"


class DailyAuthenticationError(CommunicationProviderUnavailable):
    default_detail = "Daily credentials are invalid or not configured."
    default_code = "daily_authentication_failed"


class DailyRoomCreationError(CommunicationProviderUnavailable):
    default_detail = "The Daily room could not be created."
    default_code = "daily_room_creation_failed"


class DailyRoomNotFoundError(APIException):
    status_code = 404
    default_detail = "The Daily room was not found."
    default_code = "daily_room_not_found"


class DailyTokenGenerationError(CommunicationProviderUnavailable):
    default_detail = "The Daily meeting token could not be generated."
    default_code = "daily_token_generation_failed"


class DailyRateLimitError(CommunicationProviderUnavailable):
    default_detail = "Daily temporarily rate limited this request."
    default_code = "daily_rate_limited"


class DailyProviderUnavailable(CommunicationProviderUnavailable):
    default_detail = "Daily is temporarily unavailable."
    default_code = "daily_provider_unavailable"
