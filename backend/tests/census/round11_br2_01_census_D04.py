"""The released-place notice's re-check: "pay to keep your place" is only current while ``pay_by > now`` (database-free)."""
from types import SimpleNamespace as NS

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, key


def opened_notice_is_current(case, patch):
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces import platform
    from apps.payments.models import Payment

    patch.setattr("django.utils.timezone.now", lambda: case.now)
    patch.setattr(platform, "feature_enabled", lambda space, feature: True)
    patch.setattr(Payment, "objects", NS(filter=lambda **_: NS(exists=lambda: True)))
    event = NS(status=Event.Status.PUBLISHED, makerspace=object(), makerspace_id=1)
    for pay_by, current in ((case.now - EDGE, False), (case.now, False), (case.now + EDGE, True)):
        row = NS(pk=1, event=event, pay_by=pay_by, status=EventRegistration.Status.REGISTERED)
        yield Probe({"registration": row, "event_name": "pay_window_opened"}, current)


CASES = {key("events.notices_pay_window", "_current"):
         point_adapter(key("events.notices_pay_window", "_current"), opened_notice_is_current)}
