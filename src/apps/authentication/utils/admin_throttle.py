import hashlib
from datetime import UTC, datetime

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.authentication.models import RateLimitCounter

WINDOW_SECONDS = 15 * 60
ATTEMPT_LIMIT = 10


@transaction.atomic
def admin_sign_in_retry_after(username: str) -> int:
    now = int(timezone.now().timestamp())
    window = now - now % WINDOW_SECONDS
    counter, _ = RateLimitCounter.objects.get_or_create(
        limit_key=hashlib.sha256(username.encode()).hexdigest(),
        scope="admin_password_sign_in",
        window_start=datetime.fromtimestamp(window, UTC),
        defaults={"window_seconds": WINDOW_SECONDS, "hit_count": 0},
    )
    counted = RateLimitCounter.objects.filter(
        pk=counter.pk, hit_count__lt=ATTEMPT_LIMIT
    ).update(hit_count=F("hit_count") + 1)
    return 0 if counted else window + WINDOW_SECONDS - now
