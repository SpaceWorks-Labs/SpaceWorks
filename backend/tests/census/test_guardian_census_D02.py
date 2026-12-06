"""Guardian signatures: member and staff HTTP surfaces share the same receipt."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import GuardianConsent
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from apps.makerspaces import minors
from apps.makerspaces.models import CommunityPolicy
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_j1 import manager, space as make_space, user
from tests.makerspaces.test_minors_consent import _record

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_member_accounts]
CASES = {
    "apps.makerspaces.views_community_member.GuardianConsentSignView:POST": "member",
    "apps.admin_api.views_community_minors.MinorConsentRecordView:POST": "staff",
}


@pytest.fixture(scope="module")
def guardian_world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), seed_context():
        # The module fixture's atomic block would retain every tenant-write admission's shared
        # source-gate xact lock on this connection, and the census HTTP guard rejects dispatch under
        # one. Admit the setup writers on the dedicated boundary connection (as local_row does).
        # This mirrors _setup() step for step; it is inlined because the boundary needs the space pk.
        makerspace = make_space("census-d02-guardian")
        with boundary_tenant_write(makerspace.pk):
            makerspace.enabled_modules = sorted(set(makerspace.enabled_modules or []) | {"membership"})
            makerspace.save(update_fields=["enabled_modules"])
            features_on(makerspace, "minors")
            CommunityPolicy.objects.create(makerspace=makerspace, minors_admitted=True)
            staff, child = manager(makerspace), user("census-d02-guardian-child")
            minors.publish_terms(staff, makerspace, "I consent to my child using the space.", "v1")
            guardian = user("census-d02-parent")
            profile = _record(makerspace, staff, child, guardian_user=guardian)
        yield makerspace, staff, guardian, profile


def request_for(world, surface, transport):
    space, staff, guardian, profile = world
    actor = guardian if surface == "member" else staff
    route = "member-guardian-consent-sign" if surface == "member" else "admin-minor-consent-record"
    context = world_for(space, actor, profile=profile)
    return prepare_replay(context, reverse(route, args=[space.pk, profile.pk]), transport=transport)


@pytest.mark.parametrize("contract", sorted(CASES))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_signature_retry_returns_the_same_row_and_audits_once(guardian_world, contract, transport):
    request = request_for(guardian_world, CASES[contract], transport)
    key = request.body["operation_id"]
    audits = AuditLog.objects.filter(action="membership.guardian_consent_signed").count()
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    assert GuardianConsent.objects.filter(operation_id=key).count() == 1
    assert AuditLog.objects.filter(action="membership.guardian_consent_signed").count() == audits + 1
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (201, first.data)
    unchanged(before)


@pytest.mark.parametrize("contract", sorted(CASES))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_signature_key_cannot_be_reused_for_a_changed_signature(guardian_world, contract, transport):
    request = request_for(guardian_world, CASES[contract], transport)
    different = request.changed({"signed_name": "A Different Guardian"})
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    before = request.effects()
    conflict = different.send()
    with replay_assertion():
        assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_id_reused")
        unchanged(before)
