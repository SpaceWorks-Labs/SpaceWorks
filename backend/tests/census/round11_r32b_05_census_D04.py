"""Round 32 lane B shard 05 (decisions 627, 760, 1016): per-day quota counters.

Tenant counters follow the SPACE's local day (a New York day that differs from the UTC day by construction); the platform OTP counters are an operator
accounting period and follow the UTC day (``tests/census/quota_cases_census_D04.py`` documents that choice).

* ``limits_reservations.reserve_notification_quota``  the ``DailyNotificationCounter`` row is keyed by the local day; the cap is per local day, so at the next local midnight the
  channel is open again.
* ``usage_snapshot.usage_snapshot``  the ``email`` resource reads the local-day ``DailyEmailCounter``: ``D`` before local midnight, ``D + 1`` after.
* ``limits_reservations.reserve_platform_otp_quota`` / ``reserve_platform_otp_sms_quota``  the counter day is the UTC date of the call: a cap of one is spent at ``00:00Z - 1us`` and open again at ``00:00Z``.
"""
from datetime import UTC, datetime, timedelta

from django.conf import settings as dj

from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def notification(case, patch):
    from apps.integrations.models import DailyNotificationCounter
    from apps.makerspaces.limits_reservations import reserve_notification_quota
    world = mk_world(case)
    world.space.resource_limit_overrides = {"discord": 1}
    world.space.save(update_fields=["resource_limit_overrides"])
    end = case.bounds[1]
    freeze(patch, end - EDGE)
    assert reserve_notification_quota(world.space, "discord") is True, case.name
    assert reserve_notification_quota(world.space, "discord") is False, (case.name, "cap of one is spent for the local day")
    freeze(patch, end)
    assert reserve_notification_quota(world.space, "discord") is True, (case.name, "next local day")
    days = sorted(DailyNotificationCounter.objects.filter(makerspace=world.space).values_list("day", flat=True))
    assert days == [case.date, case.date + DAY], (case.name, days)


def snapshot(case, patch):
    from apps.integrations.models import DailyEmailCounter
    from apps.makerspaces.usage_snapshot import usage_snapshot
    world = mk_world(case)
    DailyEmailCounter.objects.create(makerspace=world.space, day=case.date, count=3)
    DailyEmailCounter.objects.create(makerspace=world.space, day=case.date + DAY, count=9)
    end = case.bounds[1]
    for at, expected in ((end - EDGE, 3), (end, 9)):
        freeze(patch, at)
        used = {row["key"]: row["used"] for row in usage_snapshot(world.space)["resources"]}
        assert used["email"] == expected, (case.name, at, used.get("email"))


def utc_cap(counter_model):
    def run(case, patch):
        from apps.makerspaces import domain_verification
        midnight = datetime(case.now.year, case.now.month, case.now.day, tzinfo=UTC)
        spend = {"otp_email": ("reserve_platform_otp_quota", False), "otp_sms": ("reserve_platform_otp_sms_quota", True)}[counter_model]
        name, self_host = spend
        patch.setattr(domain_verification, "is_self_host", lambda: self_host)
        if counter_model == "otp_email":
            patch.setattr(dj, "MANAGED_RESOURCE_LIMITS", {"otp_email": 1}, raising=False)
            from apps.accounts.models import DailyOtpEmailCounter as Counter
        else:
            patch.setattr(dj, "OTP_SMS_DAILY_CAP", 1, raising=False)
            from apps.integrations.models_sms import DailyOtpSmsCounter as Counter
        from apps.makerspaces import limits_reservations
        reserve = getattr(limits_reservations, name)
        freeze(patch, midnight - EDGE)
        assert reserve() is True and reserve() is False, (case.name, "cap of one spent on the UTC day before")
        freeze(patch, midnight)
        assert reserve() is True, (case.name, "a new UTC day reopens the cap")
        days = sorted(Counter.objects.values_list("day", flat=True))
        assert days == [midnight.date() - DAY, midnight.date()], (case.name, days)
    return run


_L = "makerspaces.limits_reservations"
CASES = {
    key(_L, "reserve_notification_quota"): notification,
    key("makerspaces.usage_snapshot", "usage_snapshot"): snapshot,
    key(_L, "reserve_platform_otp_quota"): utc_cap("otp_email"),
    key(_L, "reserve_platform_otp_sms_quota"): utc_cap("otp_sms"),
}
DATABASE_CASES = set(CASES)
