"""Round 28 shard 02 (decisions 627, 760): desk collection and scanned-code resolution, New York space, real functions.

* ``services_checkin_sync._registration_for``  a scanned SWEC2 code resolves only while ``expires_at > now`` (a credential expiring AT the clock is dead); badge desk print is the only switch doubled
* ``services_checkin.collect_at_desk``         a cash/card receipt taken at the desk is dated the instant of collection (``received_at`` defaults to ``now``), an explicit instant is kept
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_05_census_D04 import _issued
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_E = "events."


def registration_for(invoke, case, patch):
    from apps.events.credentials.workflow import owner_payload
    from apps.events.member_ticket_read import owner_ticket_read
    end = case.bounds[1]
    for at, dead in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        _, event, operator, member, registration, credential = _issued(case, patch)
        payload = owner_ticket_read(registration, actor=member, project=lambda: owner_payload(registration, actor=member))
        patch.setattr("apps.events.badge_prints.desk_print_on", lambda makerspace: True)
        freeze(patch, at)
        got = invoke(event, payload)
        assert (got is None) is dead, (case.name, at)
        if not dead:
            assert got.pk == registration.pk, (case.name, at)
        patch.setattr("apps.events.badge_prints.desk_print_on", lambda makerspace: False)
        assert invoke(event, payload) is None, (case.name, at)  # desk print off: a v2 code never resolves
    assert invoke(event, "not-a-code") is None


def collect(invoke, case, patch):
    from apps.makerspaces.models import Makerspace
    from apps.payments.models import ManualSettlement, Payment
    from tests.events.orders_helpers import ticketed_event, verified
    from tests.events.ticketing_helpers import signup
    end = case.bounds[1]
    space, event, staff, ticket = ticketed_event(None, amount=15)
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    regs = []
    for _ in range(3):
        guest = verified("guest" + uuid4().hex[:8])
        assert signup(event, guest, ticket_type_id=ticket.pk).status_code == 201
        regs.append(guest.event_registrations.get())
    for at, registration in zip((end - EDGE, end, end + EDGE), regs, strict=True):
        freeze(patch, at)
        invoke(registration, actor=staff, method="cash")
        payment = Payment.objects.get(subject_type="event_registration", subject_id=registration.pk)
        assert payment.status == "paid_offline", (case.name, at)
        assert ManualSettlement.objects.filter(payment=payment).get().received_at == at, (case.name, at)  # the desk day is the instant of collection
    other = verified("guest" + uuid4().hex[:8])
    assert signup(event, other, ticket_type_id=ticket.pk).status_code == 201
    explicit = end - timedelta(days=7)
    invoke(other.event_registrations.get(), actor=staff, method="cash", received_at=explicit)
    assert ManualSettlement.objects.get(payment__subject_id=other.event_registrations.get().pk).received_at == explicit, case.name


CASES = {
    key(_E + "services_checkin_sync", "_registration_for"): callable_case(key(_E + "services_checkin_sync", "_registration_for"), registration_for),
    key(_E + "services_checkin", "collect_at_desk"): callable_case(key(_E + "services_checkin", "collect_at_desk"), collect),
}
DATABASE_CASES = set(CASES)
