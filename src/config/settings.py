"""Django settings for the KANYA backend."""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DJANGO_DEBUG", "true").lower() == "true"
secret_key = os.getenv("DJANGO_SECRET_KEY")
if not DEBUG and not secret_key:
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DEBUG is disabled.")
SECRET_KEY = secret_key or "unsafe-development-key"

# Add device LAN addresses through DJANGO_ALLOWED_HOSTS for local device testing.
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
RENDER_EXTERNAL_HOSTNAME = os.getenv("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
if RENDER_EXTERNAL_HOSTNAME:
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_EXTERNAL_HOSTNAME}")
SECURE_PROXY_SSL_HEADER = (
    ("HTTP_X_FORWARDED_PROTO", "https") if RENDER_EXTERNAL_HOSTNAME else None
)
SECURE_SSL_REDIRECT = not DEBUG
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.core",
    "apps.users",
    "apps.authentication",
    "apps.communications",
    "apps.payments",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]
if not DEBUG:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "config.urls"
TEMPLATES: list[dict[str, object]] = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    },
]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

database_url = os.getenv("DATABASE_URL")
if database_url:
    database_config = dict(
        dj_database_url.parse(
            database_url,
            conn_max_age=60,
            conn_health_checks=True,
            ssl_require=not DEBUG,
        )
    )
elif not DEBUG:
    raise ImproperlyConfigured("DATABASE_URL must be set when DEBUG is disabled.")
else:
    database_config = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("POSTGRES_DB", "kanya"),
        "USER": os.getenv("POSTGRES_USER", "kanya"),
        "PASSWORD": os.getenv("POSTGRES_PASSWORD", "kanya"),
        "HOST": os.getenv("POSTGRES_HOST", "localhost"),
        "PORT": os.getenv("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
DATABASES = {"default": database_config}

AUTH_PASSWORD_VALIDATORS: list[dict[str, str]] = []
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES: dict[str, dict[str, str]] = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "users.User"
ACCESS_TOKEN_TTL_SECONDS = int(os.getenv("ACCESS_TOKEN_TTL_SECONDS", "900"))
REFRESH_TOKEN_TTL_SECONDS = int(os.getenv("REFRESH_TOKEN_TTL_SECONDS", "2592000"))
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "")
KANYA_ENVIRONMENT = os.getenv(
    "KANYA_ENVIRONMENT", os.getenv("HIMA_ENVIRONMENT", "development")
)
AGORA_APP_CERTIFICATE = os.getenv("AGORA_APP_CERTIFICATE", "")
AGORA_TOKEN_TTL_SECONDS = int(os.getenv("AGORA_TOKEN_TTL_SECONDS", "3600"))
DAILY_API_KEY = os.getenv("DAILY_API_KEY", "")
DAILY_DOMAIN = os.getenv("DAILY_DOMAIN", "")
DAILY_API_BASE_URL = os.getenv("DAILY_API_BASE_URL", "https://api.daily.co/v1")
DAILY_HTTP_TIMEOUT_SECONDS = float(os.getenv("DAILY_HTTP_TIMEOUT_SECONDS", "5"))
DAILY_MEETING_TOKEN_TTL_SECONDS = int(
    os.getenv("DAILY_MEETING_TOKEN_TTL_SECONDS", "1800")
)
DAILY_ROOM_TTL_SECONDS = int(os.getenv("DAILY_ROOM_TTL_SECONDS", "86400"))
DAILY_MAX_ROOM_PARTICIPANTS = int(os.getenv("DAILY_MAX_ROOM_PARTICIPANTS", "200"))
DAILY_WEBHOOK_HMAC_SECRET = os.getenv("DAILY_WEBHOOK_HMAC_SECRET", "")
DAILY_WEBHOOK_TOLERANCE_SECONDS = int(
    os.getenv("DAILY_WEBHOOK_TOLERANCE_SECONDS", "300")
)
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")
CASHFREE_ENV = os.getenv("CASHFREE_ENV", "sandbox").strip().lower()
CASHFREE_APP_ID = os.getenv("CASHFREE_APP_ID", "").strip()
CASHFREE_SECRET_KEY = os.getenv("CASHFREE_SECRET_KEY", "").strip()
CASHFREE_API_VERSION = os.getenv("CASHFREE_API_VERSION", "2025-01-01").strip()
REFERRAL_SHARE_URL = os.getenv("REFERRAL_SHARE_URL", "").strip()

CASHFREE_RETURN_URL = os.getenv("CASHFREE_RETURN_URL", "").strip()
CASHFREE_WEBHOOK_URL = os.getenv("CASHFREE_WEBHOOK_URL", "").strip()
CASHFREE_HTTP_TIMEOUT_SECONDS = float(os.getenv("CASHFREE_HTTP_TIMEOUT_SECONDS", "10"))

REST_FRAMEWORK: dict[str, object] = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exception_handler.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "communications": "60/min",
        "moderation_reports": "20/hour",
        "support_requests": "120/min",
        "admin_password_sign_in": "60/min",  # nosec B105
        "profile_portrait_read": "120/min",  # nosec B105
        "profile_portrait_write": "20/hour",  # nosec B105
        "daily_webhook": "600/min",  # nosec B105
        "cashfree_webhook": "600/min",  # nosec B105
    },
}
LOGGING: dict[str, object] = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "{levelname} {asctime} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
        },
    },
    "loggers": {
        "apps.api": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}
SPECTACULAR_SETTINGS: dict[str, object] = {
    "TITLE": "KANYA Application API",
    "DESCRIPTION": "REST API for the KANYA application backend.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "ConversationTypeEnum": (
            "apps.communications.models.conversation_model.ConversationType.choices"
        ),
    },
}
