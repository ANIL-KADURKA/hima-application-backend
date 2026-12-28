from typing import Literal
from uuid import UUID

from django.db.models import Q

from apps.communications.models import ContactBlock, ContactBlockScope


def is_contact_blocked(
    first_id: UUID, second_id: UUID, kind: Literal["calls", "messages"]
) -> bool:
    return (
        ContactBlock.objects.filter(scope__in=(ContactBlockScope.BOTH.value, kind))
        .filter(
            Q(blocker_id=first_id, blocked_id=second_id)
            | Q(blocker_id=second_id, blocked_id=first_id)
        )
        .exists()
    )


def blocked_call_peers(user_id: UUID) -> Q:
    rules = ContactBlock.objects.filter(
        scope__in=(ContactBlockScope.BOTH.value, ContactBlockScope.CALLS.value)
    )
    return Q(pk__in=rules.filter(blocker_id=user_id).values("blocked_id")) | Q(
        pk__in=rules.filter(blocked_id=user_id).values("blocker_id")
    )
