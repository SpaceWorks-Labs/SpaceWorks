"""Round 23 shard 14 (decisions 627, 760): event staff-grant invitations on the CX world (``round11_r23_world_cx.cx_world``), New York space, real services.

* ``services_staff_grants.redeem_invite`` / ``._redeem_admission``  an invitation is redeemable while ``now < expires_at``; one expiring AT the clock is refused (``NotFound``), one microsecond earlier it
  grants the permissions (the check runs both before and again inside the write boundary's admission)
"""
from uuid import uuid4

from tests.census.round11_r23_world_cx_census_D04 import cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key


def redeem(scenario, patch):
    from rest_framework.exceptions import NotFound
    from apps.events import services_staff_grants
    from apps.events.models import EventStaffGrant, EventStaffGrantInvite
    from tests.events.checkin_helpers import make_member
    with cx_world(scenario, patch) as w:
        for at, dead in zip(probes(scenario)[1], (False, True, True), strict=True):
            invite, token = services_staff_grants.create_invite(w.event, actor=w.actor, permissions=["check_in"])
            EventStaffGrantInvite.objects.filter(pk=invite.pk).update(expires_at=w.end)
            redeemer = make_member(w.space, "r23" + uuid4().hex[:8])
            freeze(patch, at)
            try:
                services_staff_grants.redeem_invite(token, actor=redeemer)
                refused = False
            except NotFound:
                refused = True
            assert refused is dead, (scenario.name, at)
            assert EventStaffGrant.objects.filter(event=w.event, user=redeemer).exists() is (not dead), (scenario.name, at)


CASES = {
    key("events.services_staff_grants", "redeem_invite"): redeem,
    key("events.services_staff_grants", "_redeem_admission"): redeem,
}
DATABASE_CASES = set(CASES)
