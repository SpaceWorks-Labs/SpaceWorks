"""One view over EVERY registry limit key: label, unit, area, effective limit and usage (owner rule 261).

Plan rows (``usage.plan_usage``) and ``makerspaces.usage_snapshot`` used to read only the old numeric
keys. This module gives them the whole registry (``KNOWN_LIMIT_KEYS`` minus the boolean
``custom_domain``) grouped by console area, using the same counters enforcement uses.
"""
from django.utils.translation import gettext

from apps.makerspaces.limit_registry import AREA_ORDER, area_of
from apps.makerspaces.limits_core import (
    BOOLEAN_LIMIT_KEYS, EXTRA_QUOTA_LIMIT_KEYS, KNOWN_LIMIT_KEYS, NUMERIC_LIMIT_KEYS,
    PLATFORM_CREDENTIAL_LIMIT_KEYS, RESOURCE_LABELS, SPACE_QUOTA_LIMIT_KEYS, resource_limit,
)

BYTE_KEYS = frozenset({"storage", "upload_bytes", "storage_evidence_bytes", "storage_public_images_bytes",
                       "adapter_media_bytes"})
NEW_KEYS = SPACE_QUOTA_LIMIT_KEYS | PLATFORM_CREDENTIAL_LIMIT_KEYS | EXTRA_QUOTA_LIMIT_KEYS
AMOUNT_KEYS = frozenset({"payments_monthly_amount", "platform_payments_monthly_amount"})


def amount_usage(makerspace, key, limit):
    """Presentation only: exact labelled amounts, never a sum of unlike currencies (547.3)."""
    from decimal import Decimal
    from django.db.models import Sum
    from apps.payments.models import Payment
    from .space_quotas import month_start

    rows = Payment.objects.filter(makerspace=makerspace, created_at__gte=month_start()).exclude(
        status=Payment.Status.CANCELED)
    if key == "platform_payments_monthly_amount":
        rows = rows.filter(stripe_provider=Payment.StripeProvider.CONNECT)
    amounts = []
    try:
        totals = list(rows.order_by("currency").values("currency").annotate(total=Sum("amount")))
    except Exception:  # preserve the usage pages' unavailable-counter contract
        return {"used": None, "amounts": None, "percent": None}
    for row in totals:
        used = row["total"]
        remaining = None if limit is None else max(Decimal(0), Decimal(limit) - used)
        percent = None if limit is None else 100.0 if limit == 0 else round(used * 100 / limit, 1)
        amounts.append({"currency": row["currency"].upper(), "used": format(used.normalize(), "f"),
                        "remaining": None if remaining is None else format(remaining.normalize(), "f"), "percent": percent})
    # The worst individual currency drives warnings; there is no aggregate money value.
    return {"used": None, "amounts": amounts,
            "percent": max((a["percent"] for a in amounts if a["percent"] is not None),
                           default=100.0 if limit == 0 else None)}


def reads_money(actor, makerspace):
    """Money totals cover the whole space, so staff limited to a unit do not see them (decision 2297)."""
    from apps.accounts import rbac
    from apps.makerspaces.member_unit_scope import is_narrowed
    return not is_narrowed(actor, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)


def reader_rows(rows, money):
    """`rows` for one reader: without `money`, an amount row keeps its limit and nothing that shows the total."""
    if money:
        return rows
    hidden = {"used": None, "amounts": None, "percent": None, "remaining": None, "level": "ok"}
    return [{**row, **{name: value for name, value in hidden.items() if name in row}}
            if row["key"] in AMOUNT_KEYS else row for row in rows]


def registry_keys():
    """Every countable limit key, grouped by console area (area order, then key)."""
    keys = KNOWN_LIMIT_KEYS - BOOLEAN_LIMIT_KEYS
    return sorted(keys, key=lambda key: (AREA_ORDER.index(area_of(key)) if area_of(key) in AREA_ORDER else 99, key))


def label_of(key):
    from .extra_quotas import SPECS
    from .platform_limits import LABELS as PLATFORM_LABELS
    from .space_quotas import LABELS as QUOTA_LABELS
    if key in RESOURCE_LABELS:
        return RESOURCE_LABELS[key]
    if key in SPECS:
        return SPECS[key][1]
    label = QUOTA_LABELS.get(key) or PLATFORM_LABELS.get(key)
    return gettext(label) if label else key


def unit_of(key):
    """Money usage is a per-currency decimal string, distinct from integer counters."""
    return "amount" if key in AMOUNT_KEYS else "bytes" if key in BYTE_KEYS else "count"


def effective_limit(makerspace, key):
    """Override > plan > none for any key (the resolvers behind each family all share that order)."""
    if key in NUMERIC_LIMIT_KEYS:
        return resource_limit(makerspace, key)
    if key in SPACE_QUOTA_LIMIT_KEYS:
        from .space_quotas import quota_limit
        return quota_limit(makerspace, key)
    if key in PLATFORM_CREDENTIAL_LIMIT_KEYS:
        from .platform_limits import platform_limit
        return platform_limit(makerspace, key)
    from .space_quotas import quota_limit
    return quota_limit(makerspace, key)


def used_of(makerspace, key):
    """Current usage for a NEW-family key (the numeric keys keep their own counters); None if uncountable."""
    try:
        if key in AMOUNT_KEYS:
            return None  # amount_usage supplies the labelled currency partitions
        if key in SPACE_QUOTA_LIMIT_KEYS:
            from .space_quotas import quota_used
            return quota_used(makerspace, key)
        if key in PLATFORM_CREDENTIAL_LIMIT_KEYS:
            from .platform_limits import platform_used
            return platform_used(makerspace, key)
        from .extra_quotas import extra_used
        return extra_used(makerspace, key)
    except Exception:  # a counter of a tombstoned or missing app must not break a usage page
        return None
