"""Round 32 lane D shard 19 (decisions 627, 760, 1016): kiosk work packages and loan reminders (collaborators that only render, audit or fan out are named stand-ins; the temporal expressions are the real ones).

* ``kiosk_online_commands.work_package``  the package expires at ``min(lease.expires_at, now + 1 h)`` (elapsed hour): a lease ending before the hour wins, one ending exactly then ties, a later one is capped
* ``notifications_p2_reminders.deliver``  the reminder is rendered in the space's LOCAL zone: ``now`` and the loan's due instant are converted to the zone (offset from a ``zoneinfo`` oracle, so the spring/fall
  change moves it by an hour) and the fan-out revision is derived from the stored due instant, not from the clock
"""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
HOUR = timedelta(hours=1)


def work_package(case, patch):
    from django.conf import settings
    from apps.hardware_requests import kiosk_online_commands as module
    patch.setattr("apps.audit.services.record", lambda *a, **k: None)
    patch.setattr(module.audit, "record", lambda *a, **k: None)
    patch.setattr(module, "channel_meta", lambda lease, kind, **extra: {})
    patch.setattr("apps.hardware_requests.direct_loan_views._borrower_for_makerspace", lambda space, pk, user: NS(display_name="Ada", username="ada"))
    patch.setattr(settings, "KIOSK_COMMAND_MAX_AGE_SECONDS", 60, raising=False)
    # b2f1362ab: the package is recorded under the space's write lock.
    patch.setattr(module, "lock_makerspaces", lambda ids, **kwargs: None)
    patch.setattr(module, "transaction", NS(atomic=nullcontext))
    station = NS(makerspace=NS(pk=1))
    ends = case.bounds[1]
    for now, expected in ((ends - HOUR - EDGE, ends - EDGE), (ends - HOUR, ends), (ends - HOUR + EDGE, ends)):
        freeze(patch, now)
        package = module.work_package(station=station, lease=NS(expires_at=ends), user=NS(pk=1), kind="direct_handout", pk=5)
        assert package["expires_at"] == expected and package["status"] == "prospective", (case.name, now)


def deliver(case, patch):
    from apps.hardware_requests import notifications_p2_reminders as module
    seen = {}
    patch.setattr(module, "hardware_context", lambda loan, staff: {"request": NS(pk=9, return_due_at=loan.return_due_at, _frozen=True)})
    patch.setattr(module, "render", lambda *args, **kwargs: seen.update(context=args[4]) or {"text_body": "t", "html_body": "h"})
    patch.setattr(module, "local_link", lambda space, area: "link")
    patch.setattr(module, "content", lambda rendered, **kwargs: rendered)
    patch.setattr(module, "revision", lambda due, kind, offset: ("rev", due.isoformat(), kind, offset))
    patch.setattr(module, "fanout", lambda **kwargs: kwargs)
    inner = getattr(module.deliver, "__wrapped__", module.deliver)
    for at in edges(case):
        freeze(patch, at)
        due = at + timedelta(days=1)
        loan = NS(pk=9, return_due_at=due, requester=NS(pk=3))
        out = inner(NS(pk=1), loan, NS(kind="before_due", offset_seconds=-3600), NS(body="Please return"), NY)
        context = seen["context"]
        assert context["now"].utcoffset() == at.astimezone(NY).utcoffset() and context["now"] == at, (case.name, at)
        shown = context["request"].return_due_at
        assert shown.utcoffset() == due.astimezone(NY).utcoffset() and shown == due, (case.name, at)
        assert out["version"] == ("rev", due.isoformat(), "before_due", -3600) and out["context"]["due_at"] == due.isoformat(), (case.name, at)


_H = "hardware_requests."
CASES = {key(_H + "kiosk_online_commands", "work_package"): work_package, key(_H + "notifications_p2_reminders", "deliver"): deliver}
