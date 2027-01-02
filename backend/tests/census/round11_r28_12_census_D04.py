"""Round 28 shard 12 (decisions 627, 760): badge sheets and the write-boundary preflight, New York space, real functions.

* ``services_badges.prepare_badges``    the render snapshots are stamped ``created_at = now`` and live exactly 5 ELAPSED minutes (``expires_at = now + 5 min``), whatever the scenario day
* ``services_preflight.preflight``      the transfer-accept preflight finds a pending offer only while ``expires_at > now`` (``Http404`` from the expiry instant), on the CX world of the r23 transfer proof
"""
from datetime import timedelta
from uuid import uuid4

from django.http import Http404

from tests.events.admitted_setup_r41_cx11a import admitted
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_05_census_D04 import _world
from tests.census.round11_r23_13_census_D04 import _setup
from tests.census.round11_r23_world_cx_census_D04 import cx_world, probes
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_E = "events."


def prepare_badges(invoke, case, patch):
    from tests.events.checkin_helpers import register
    end, space, event, staff, new_member = _world(case, patch)
    for at in (end - EDGE, end, end + EDGE):
        registration = register(event, new_member())
        freeze(patch, at)
        with admitted(event, staff, command="services_registration_state.approve_registration", permission="manage_registrations", context={"member": registration.member}):
            _, snapshots = invoke(event, [registration.pk], actor=staff)
        assert [(row.created_at, row.expires_at) for row in snapshots] == [(at, at + timedelta(minutes=5))], (case.name, at)


def preflight(invoke, case, patch):
    from apps.events.models import EventTicketTransfer
    from apps.events.orders_attendees import token_digest
    from apps.events.transfers import _accept
    with cx_world(case, patch) as w:
        registration, recipient = _setup(w)
        for at, dead in zip(probes(case)[1], (False, True, True), strict=True):
            token = uuid4().hex
            transfer = EventTicketTransfer.objects.create(makerspace=w.space, registration=registration, from_member=registration.member,
                to_email=recipient.email.strip().lower(), token_digest=token_digest(token), expires_at=w.end)
            freeze(patch, at)
            values = {"actor": registration.member, "registration": registration, "transfer_id": transfer.pk, "transfer_token_digest": token_digest(token)}
            try:
                invoke(_accept, values, w.event)
                refused = False
            except Http404:
                refused = True
            assert refused is dead, (case.name, at)
            EventTicketTransfer.objects.filter(registration=registration).delete()


CASES = {
    key(_E + "services_badges", "prepare_badges"): callable_case(key(_E + "services_badges", "prepare_badges"), prepare_badges),
    key(_E + "services_preflight", "preflight"): callable_case(key(_E + "services_preflight", "preflight"), preflight),
}
DATABASE_CASES = set(CASES)
