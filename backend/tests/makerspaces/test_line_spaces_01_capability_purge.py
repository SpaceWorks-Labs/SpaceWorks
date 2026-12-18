import pytest

from apps.card_designs.models_numbering import CardNumberCounter
from apps.card_designs.staff_card_numbering import SCHEME_KEY
from apps.machines.models import MachineDowntime
from apps.makerspaces.capability_purge import preview, purge_capability
from apps.makerspaces.constants import MACHINES_MAINTENANCE
from tests.machines.test_tagout_c3 import space_with_tagout
from tests.makerspaces.test_capability_purge import off, superadmin
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def test_maintenance_purge_keeps_active_safety_tagout():
    world = space_with_tagout("purge-maintenance-keeps-safety")
    machine = world.machines[0]
    from apps.machines.tagout import tag_out

    tag_out(machine, world.staff, "Unsafe")
    off(world.space, MACHINES_MAINTENANCE)

    assert preview(world.space, MACHINES_MAINTENANCE)["downtime_periods"] == 0
    purge_capability(world.space, MACHINES_MAINTENANCE, superadmin("maintenance-purge-root"))
    assert MachineDowntime.objects.filter(machine=machine, kind=MachineDowntime.Kind.TAGOUT,
                                          ended_at__isnull=True).exists()


def test_member_card_numbering_purge_keeps_the_staff_counter():
    space = make_space("purge-member-counter-only")
    member = CardNumberCounter.objects.create(makerspace=space, scheme_key="default", next_value=2)
    staff = CardNumberCounter.objects.create(makerspace=space, scheme_key=SCHEME_KEY, next_value=7)
    off(space, "membership.card_numbering")

    assert preview(space, "membership.card_numbering")["card_number_counters"] == 1
    assert preview(space, "membership.staff_cards")["staff_card_counters"] == 1
    counts = purge_capability(space, "membership.card_numbering", superadmin("counter-purge-root"))
    assert counts["card_number_counters"] == 1
    assert not CardNumberCounter.objects.filter(pk=member.pk).exists()
    staff.refresh_from_db()
    assert staff.next_value == 7
