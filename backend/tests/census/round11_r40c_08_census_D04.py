"""D04 round 40C shard 08 (accounts): security notices sent again after an interrupted delivery.

A late text carries the instant of the first attempt, and nothing is sent once the lasting limit has passed. The limit is
the New York midnight ending the scenario day.
"""
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import key


def _printed(at):
    from django.conf import settings
    there = at.astimezone(ZoneInfo(settings.TIME_ZONE))
    return f"When: {there.day} {there:%b %Y, %H:%M} {there.tzname()}"


def dated(invoke, case, patch):
    for at in probes(case):
        freeze(patch, case.now)  # the printed instant is the given one, never the sending clock
        assert invoke(("Subject", "Body"), at) == ("Subject", f"Body\n\n{_printed(at)}", ""), (case.name, at)


def notice_again(invoke, case, patch):
    from datetime import timedelta
    from apps.integrations.stale_pending import LASTING_LIMIT
    assert LASTING_LIMIT == timedelta(days=7)  # the length itself: a changed number fails
    from apps.integrations.stale_pending import LASTING_LIMIT
    asked = []
    user = NS(pk=7)
    patch.setattr("apps.accounts.models.User",
                  NS(objects=NS(filter=lambda **given: asked.append(given) or NS(first=lambda: user))))
    patch.setattr("apps.accounts.account_merge_mail.linked_notice", lambda: ("Linked", "Body"))
    end = case.bounds[1]
    log = NS(created_at=end - LASTING_LIMIT, source_id=7, source_metadata={"notice": "account_merged"},
             to_email="Owner@Example.test")
    for at, sent in zip(probes(case), (True, True, False), strict=True):
        freeze(patch, at)
        expected = ("Linked", f"Body\n\n{_printed(log.created_at)}", "") if sent else None
        assert invoke(log) == expected, (case.name, at)
    assert asked == [{"pk": 7, "is_tenant_dump_stub": False}] * 2


def _case(name, exercise):
    operation = key("accounts.security_alert_delivery", name)
    return operation, callable_case(operation, exercise)


CASES = dict((_case("_dated", dated), _case("_notice_again", notice_again)))
