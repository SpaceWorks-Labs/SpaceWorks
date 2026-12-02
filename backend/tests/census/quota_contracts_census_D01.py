"""Partition the live limit registry into executable D01 gate contracts.

Existing CX7 creator/transport proofs remain separate from these shared gates.
No absent key is inferred to be exempt or unlimited.
"""
from apps.makerspaces.limit_modules import module_of
from apps.makerspaces.limit_registry import ENFORCEMENT
from apps.makerspaces.limits_core import (
    BOOLEAN_LIMIT_KEYS, CAP_LIMIT_KEYS, EXTRA_QUOTA_LIMIT_KEYS, KNOWN_LIMIT_KEYS,
    NUMERIC_LIMIT_KEYS, PLATFORM_CREDENTIAL_LIMIT_KEYS, PLATFORM_LIMIT_KEYS,
    SPACE_QUOTA_LIMIT_KEYS,
)
from apps.makerspaces.limits_usage import _COUNTERS
from apps.managed_hosting.extra_quotas import SPECS

EXEMPTIONS = {}
# These seams intentionally have nonnumeric/nonexception results. They still
# receive real boundary tests below/in CX7; they are not removed from the census.
SEAM_REASONS = {
    "notification_reservation": "Worker reservation returns an exact bool; typed HTTP refusal belongs to its transport.",
    "platform_refusal": "Platform credential gate returns an exact message; the calling rail/worker owns its typed response.",
    "otp_reservation": "Global OTP reservation returns a bool so a worker can refuse before invoking its provider.",
    "custom_domain": "Boolean domain entitlement has allow/refuse states rather than N/N+1 numeric capacity.",
}

# Fixed protocol expectations, independent of the exception's own CODES mapping.
MONTHLY_CODES = {
    "events_monthly": "event_quota_reached",
    "bookings_monthly": "booking_quota_reached",
    "payments_monthly_count": "payment_quota_reached",
    "payments_monthly_amount": "payment_quota_reached",
}


def key_groups():
    return {
        "numeric_counter": frozenset(_COUNTERS),
        "notification_reservation": frozenset(key for key, seam in ENFORCEMENT.items()
            if key in NUMERIC_LIMIT_KEYS and seam == ("makerspaces/limits_reservations.py", "reserve_notification_quota")),
        "extra_counter": frozenset(key for key, spec in SPECS.items() if spec[0] != "per_minute"),
        "api_rate": frozenset(key for key, spec in SPECS.items() if spec[0] == "per_minute"),
        "monthly": SPACE_QUOTA_LIMIT_KEYS,
        "platform_refusal": PLATFORM_CREDENTIAL_LIMIT_KEYS,
        "upload_cap": CAP_LIMIT_KEYS,
        "boolean": BOOLEAN_LIMIT_KEYS,
    }


def parameters(keys):
    import pytest
    from tests.areas import AREAS
    result = []
    for key in sorted(keys):
        area = module_of(key)
        marks = (getattr(pytest.mark, "area_" + area),) if area in AREAS else ()
        result.append(pytest.param(key, id=key, marks=marks))
    return result


def assert_registry_partition():
    groups = key_groups()
    flattened = [key for keys in groups.values() for key in keys]
    assert len(flattened) == len(set(flattened)), "One key must have exactly one D01 contract"
    assert set(flattened) | set(EXEMPTIONS) == set(KNOWN_LIMIT_KEYS)
    assert set(EXEMPTIONS).isdisjoint(flattened)
    assert set(SPECS) == EXTRA_QUOTA_LIMIT_KEYS
    assert set(ENFORCEMENT) == set(KNOWN_LIMIT_KEYS)
    assert set(MONTHLY_CODES) == SPACE_QUOTA_LIMIT_KEYS
    assert PLATFORM_LIMIT_KEYS == {"otp_email", "otp_sms"}, "New global quota needs a real reservation case"
    assert all(reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())
    assert all(reason.strip() and "\n" not in reason for reason in SEAM_REASONS.values())
    return groups
