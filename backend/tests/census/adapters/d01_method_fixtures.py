"""D01 round 7: fixtures for a serializer's own ``validate_<field>`` rule (the sibling of ``d01_function_validators``).

A ``validate_<name>`` method is a semantic rule the type-generic probes cannot satisfy: a confirm flag that must be
``True``, a timestamp that may not lie in the future. One entry per (serializer class, field) supplies the same
hooks as a function fixture (seed, exact-length value, extra accept/refuse cases) and, with ``inherent=False``,
replaces the type's generic endpoint cases (``date:max`` and friends), which the rule legitimately refuses.
Each entry is pinned by the source fingerprint of the method it audited, so editing the rule turns every field
it covers red until the fixture is re-reviewed.
"""
from datetime import UTC, date, datetime, timedelta

from tests.census.adapters.d01_domain_fields import SKIP, fingerprint
from tests.census.adapters.d01_function_validators import FunctionFixture


def _boundary(*args, **kwargs):
    from tests.census.boundaries_census_D01 import Boundary
    return Boundary(*args, **kwargs)


def _must_be_true(field):
    # DRF BooleanField still refuses a non-boolean token before the rule runs.
    return (_boundary("confirm:true", True), _boundary("confirm:false", False, "invalid"),
            _boundary("bool:below", -1, "invalid"), _boundary("bool:above", 2, "invalid"))


def _not_in_future_datetime(field):
    return (_boundary("datetime:min", datetime.min.replace(tzinfo=UTC)),
            _boundary("datetime:past", datetime(2000, 1, 1, tzinfo=UTC)),
            _boundary("datetime:future", datetime.max.replace(tzinfo=UTC), "invalid"),
            _boundary("datetime:below", "0000-12-31T23:59:59Z", "invalid"),
            _boundary("datetime:above", "10000-01-01T00:00:00Z", "invalid"))


def _not_in_future_date(field):
    return (_boundary("date:min", date.min), _boundary("date:future", date.max, "invalid"),
            _boundary("date:below", "0000-12-31", "invalid"), _boundary("date:above", "10000-01-01", "invalid"))


def _not_begun_anywhere(field):
    # Decision 2236: the last admitted day is today in UTC+14, the earliest zone; the day after has begun nowhere.
    latest = (datetime.now(UTC) + timedelta(hours=14)).date()
    return (*_not_in_future_date(field), _boundary("date:latest_today", latest),
            _boundary("date:day_after", latest + timedelta(days=1), "invalid"))


def _snooze_window(field):
    # now < until <= now + 30 days; both edges are refused, the middle is accepted.
    soon = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=1)
    return (_boundary("until:soon", soon), _boundary("until:past", datetime.min.replace(tzinfo=UTC), "invalid"),
            _boundary("until:far", datetime.max.replace(tzinfo=UTC), "invalid"),
            _boundary("datetime:below", "0000-12-31T23:59:59Z", "invalid"),
            _boundary("datetime:above", "10000-01-01T00:00:00Z", "invalid"))


def _entry(ref, pin, seed, cases, sized=lambda field, size: SKIP):
    return FunctionFixture(ref, pin, seed=seed, sized=sized, cases=cases, inherent=False)


def _true(ref, pin):
    return _entry(ref, pin, lambda field: True, _must_be_true)


def _now(field):
    return datetime.now(UTC).replace(microsecond=0)


METHODS = {
    ("apps.payments.serializers_reconciliation", "ManualSettlementSerializer", "received_at"): _entry(
        "apps.payments.serializers_reconciliation:ManualSettlementSerializer.validate_received_at", "2d4674e9d62a0018", _now, _not_in_future_datetime),
    ("apps.payments.serializers_refunds_offline", "ManualRefundReceiptSerializer", "refunded_at"): _entry(
        "apps.payments.serializers_refunds_offline:ManualRefundReceiptSerializer.validate_refunded_at", "f930b7dfbee0c6d0",
        _now, _not_in_future_datetime),
    ("apps.makerspaces.account_profile_children_views", "AchievementSerializer", "achieved_on"): _entry(
        "apps.makerspaces.account_profile_children_views:AchievementSerializer.validate_achieved_on", "98995a3456be79b0",
        lambda field: date(2000, 1, 1), _not_begun_anywhere),
    ("apps.notifications.views_inbox_snooze", "InboxSnoozeSerializer", "until"): _entry(
        "apps.notifications.views_inbox_snooze:InboxSnoozeSerializer.validate_until", "9057928cd9e8a03d",
        lambda field: datetime.now(UTC) + timedelta(hours=1), _snooze_window),
    ("apps.accounts.saved_details.serializers", "SavedVaultDetailPut", "save_consent"): _true(
        "apps.accounts.saved_details.serializers:SavedVaultDetailPut.validate_save_consent", "e19ac438c2e55462"),
    ("apps.events.serializers_calendar", "MemberCalendarFeedIssueSerializer", "confirm_bearer_risk"): _true(
        "apps.events.serializers_calendar:MemberCalendarFeedIssueSerializer.validate_confirm_bearer_risk", "073563d32ff210e9"),
    ("apps.events.views_short_links_admin", "RegenerateInput", "confirm"): _true(
        "apps.events.views_short_links_admin:RegenerateInput.validate_confirm", "f62f8ba2f921eae9"),
    ("apps.integrations.notification_api_serializers", "ChallengeStartSerializer", "consent"): _true(
        "apps.integrations.notification_api_serializers:ChallengeStartSerializer.validate_consent", "c3aa44767c87b446"),
    ("apps.makerspaces.serializers_guest_passes", "WaiverAcceptSerializer", "accepted"): _true(
        "apps.makerspaces.serializers_guest_passes:WaiverAcceptSerializer.validate_accepted", "efec195287203710"),
}


def method_fixture(field):
    """The fixture for this field's serializer-level rule, or None; checks the audited pin."""
    parent, name = getattr(field, "parent", None), getattr(field, "field_name", None)
    from rest_framework import serializers as s
    if isinstance(parent, s.ListField) and not name and getattr(parent, "parent", None) is not None and parent.field_name:
        parent, name = parent.parent, parent.field_name + "[]"  # a list's child is keyed ``<field>[]`` under the list's serializer
    if parent is None or not name:
        return None
    from tests.census.adapters.d01_method_fixtures_r8 import R8_METHODS
    from tests.census.adapters.d01_method_fixtures_r10 import R10_METHODS
    from tests.census.adapters.d01_method_fixtures_r12 import R12_METHODS
    entry = None
    for owner in type(parent).__mro__:  # a subclass inherits its base serializer's validate_<name> rule
        key = (owner.__module__, owner.__qualname__, name)
        entry = METHODS.get(key) or R8_METHODS.get(key) or R10_METHODS.get(key) or R12_METHODS.get(key)
        if entry is not None:
            break
    if entry is not None:
        assert fingerprint(entry.ref) == entry.pin, (entry.ref, "audited rule changed; re-review its D01 fixture")
    return entry

