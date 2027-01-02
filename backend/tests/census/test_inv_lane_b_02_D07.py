"""Lane B committed-world slot probe: reimbursement routes under the real encryption service (decision 1081 (4)).

Same differential probe as test_inv_lane_b_01_D07 (imported helpers), but the world is COMMITTED and encryption-on, so tenant
PII keys are minted through the real service (the product refuses key preparation inside an open transaction) and the home
control is a real committed request. Function-scoped; the database is flushed after each case. Kept in its own module because a
transactional flush may not share a module with the module-scoped rolled-back object world.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from tests.census.inventory_census_D07 import clients_for
from tests.census.test_inv_lane_b_01_D07 import cases, probe

pytestmark = [pytest.mark.area_tenancy, pytest.mark.inv_lane_b]


@pytest.fixture
def committed_world(django_db_setup):
    """Encryption-on COMMITTED world: a space-manager (finance) actor and a plain member per tenant, both transports."""
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.fixtures_census_D02 import seed_context
    from tests.census.test_objects_census_D07 import create
    from tests.encryption.conftest import enabled_encryption
    from tests.events.checkin_helpers import make_member
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    from uuid import uuid4
    tag = uuid4().hex[:8]  # unique per case: a committed row left by an interrupted run can never collide
    with enabled_encryption(), seed_context(transactional=True):
        home, away = live_space("d07b-home-" + tag, MODULE_KEYS), live_space("d07b-away-" + tag, MODULE_KEYS)
        manager, owner = staff_account(home, "d07b-manager-" + tag, "space_manager"), staff_account(away, "d07b-owner-" + tag, "space_manager")
        members = {home.pk: make_member(home, "d07b-member"), away.pk: make_member(away, "d07b-member")}
        for tenant, person in ((home, manager), (away, owner)):  # the manager is also a community member (D02's world shape)
            MakerspaceMembership.objects.create(
                user=person, makerspace=tenant, role=MakerspaceMembership.Role.CUSTOM, status="active",
                assigned_role=tenant.roles.get(slug="member"))
        start = timezone.now() + timedelta(days=1)
        rows, member_rows = {}, {}
        for tenant, person in ((home, manager), (away, owner)):
            event = create("events.Event", makerspace=tenant, title="D07 event", starts_at=start,
                           ends_at=start + timedelta(hours=1), status="published", is_public=True)
            rows[tenant.pk] = {"events.Event": event, "makerspaces.MakerspaceMembership":
                               MakerspaceMembership.staff_tracks.get(makerspace=tenant, user=person)}
            member_rows[tenant.pk] = {"events.Event": event, "makerspaces.MakerspaceMembership":
                                      MakerspaceMembership.objects.get(user=members[tenant.pk], makerspace=tenant)}
        yield SimpleNamespace(home=home, away=away, actor=manager, clients=clients_for(manager, home), rows=rows,
                              member_rows=member_rows, member_actor=members[home.pk],
                              member_clients=clients_for(members[home.pk], home))
        from django.contrib.contenttypes.models import ContentType
        ContentType.objects.clear_cache()  # the flush after this case recreates content types with new ids

@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,kind", cases("committed"))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_b_committed_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, committed_world):
    probe(op, converter, selector, model, kind, transport, committed_world)
