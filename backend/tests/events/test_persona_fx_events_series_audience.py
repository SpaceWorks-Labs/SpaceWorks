"""persona-fx-events F1/F15 (decision 2150): a series can end, and `members` needs the membership module.

Database-free: the recurrence engine runs on a plain object and the module switch is patched.
The PostgreSQL behaviour (create without an audience, 400 on `members`, covered pass dates) is in
`test_persona_fx_events_series_audience_db.py`.
"""

from datetime import date, datetime, time, timezone as dt_timezone
from types import SimpleNamespace
from unittest import mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.events import registration_access
from apps.events.services_recurrence import occurrences, recurrence_exhausted, rule_is_finite, validate_series_recurrence


def _series(rule, *, zone="Europe/Berlin", first=date(2027, 3, 1)):
    return SimpleNamespace(recurrence_rule=rule, dtstart_local_date=first, dtstart_local_time=time(18, 0),
                           recurrence_timezone=zone, duration_minutes=120, revision=1)


NOW = datetime(2027, 2, 1, tzinfo=dt_timezone.utc)


def test_a_four_session_count_series_has_four_dates_and_then_ends():
    series = _series("FREQ=WEEKLY;INTERVAL=1;COUNT=4")
    dates = occurrences(series, now=NOW)
    assert len(dates) == 4
    assert rule_is_finite(series.recurrence_rule)
    assert not recurrence_exhausted(series, now=NOW)
    assert recurrence_exhausted(series, now=dates[-1].starts_at)


def test_the_form_s_utc_until_parses_against_the_zoned_anchor_and_keeps_the_last_date():
    # The form writes UNTIL as the end of the chosen local day, in UTC (Berlin is UTC+1 in March before DST).
    series = _series("FREQ=WEEKLY;INTERVAL=1;UNTIL=20270322T225959Z")
    validate_series_recurrence(series)
    dates = occurrences(series, now=NOW)
    assert [row.local_start.day for row in dates] == [1, 8, 15, 22]


def test_a_floating_until_is_refused_so_the_form_must_send_utc():
    with pytest.raises(ValidationError):
        validate_series_recurrence(_series("FREQ=WEEKLY;UNTIL=20270322T235959"))


def test_an_unbounded_rule_still_caps_and_never_exhausts():
    series = _series("FREQ=WEEKLY;INTERVAL=1")
    assert len(occurrences(series, now=NOW)) == 48
    assert not recurrence_exhausted(series, now=NOW)


def _space(default):
    return SimpleNamespace(event_default_registration_audience=default)


@pytest.mark.parametrize(("membership", "accounts", "default", "expected"), [
    (False, True, "members", "accounts"), (True, True, "members", "members"),
    (False, True, "invite", "invite"), (False, True, "accounts", "accounts"),
    # Account registration off too: no audience works by default, so the stored default stays and publish refuses.
    (False, False, "members", "members"),
])
def test_the_effective_default_audience_follows_the_membership_module(membership, accounts, default, expected):
    with mock.patch.object(registration_access, "module_enabled", return_value=membership), \
            mock.patch.object(registration_access, "feature_enabled", return_value=accounts):
        assert registration_access.effective_default_audience(_space(default)) == expected


def test_saving_members_is_refused_without_the_membership_module():
    with mock.patch.object(registration_access, "module_enabled", return_value=False):
        with pytest.raises(ValidationError) as caught:
            registration_access.refuse_members_audience(_space("members"), "members")
    assert caught.value.detail["code"] == "audience_requires_membership"
    assert "registration_audience" in caught.value.detail


def test_members_saves_with_the_module_and_an_untouched_legacy_row_still_saves():
    with mock.patch.object(registration_access, "module_enabled", return_value=True):
        registration_access.refuse_members_audience(_space("members"), "members")
    with mock.patch.object(registration_access, "module_enabled", return_value=False):
        registration_access.refuse_members_audience(_space("members"), "members", "members")
        registration_access.refuse_members_audience(_space("members"), "accounts")


def test_the_member_pass_list_carries_the_covered_dates_from_its_context():
    from apps.events.views_ticketing_claims import PassTypeSerializer
    covered = [{"starts_at": "2027-03-01T17:00:00Z", "timezone_name": "Europe/Berlin"}]
    assert PassTypeSerializer(context={"covered_dates": covered}).get_covered_dates(object()) == covered
    assert PassTypeSerializer().get_covered_dates(object()) == []
