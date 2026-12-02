"""An incomplete disclosure path never reveals file/revision/switch existence."""
import pytest

from apps.accounts import rbac
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.makerspaces.models import MakerspaceMembership, MembershipAdditionalRole
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.accounts.account_factories import make_staff
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, encrypted, snapshot, block_preparation,  # noqa: F401
)
from tests.events.test_stage_disclosure_policies_r34_cx11a import private_question
from tests.events.test_stage_staff_download_r34_cx11a import download, submit
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("policy", ["organizer", "finance"])
@pytest.mark.parametrize("revision", [None, "invalid", "0", "1", "999999"])
def test_inaccessible_stage_file_has_identical_refusal_for_existing_missing_and_all_revision_inputs(
        stage_owner_world, native, cold, policy, revision, monkeypatch):
    world = stage_owner_world
    if policy == "organizer":
        private_question(world)
    submit(world, native)
    actor = make_staff(world.space, username="r35-disclosure", role_slug="event_manager" if policy == "organizer" else "inventory_manager")
    if policy == "organizer":
        membership = MakerspaceMembership.staff_tracks.get(user=actor, makerspace=world.space)
        MembershipAdditionalRole.objects.create(membership=membership, role=world.space.roles.get(slug="inventory_manager"))
        expected = (403, "finance_required")
    else:
        organization = Organization.objects.create(name="R35 finance", slug="r35-finance")
        OrganizationMakerspace.objects.create(organization=organization, makerspace=world.space, relationship="affiliate")
        OrganizationMembership.objects.create(organization=organization, user=actor, granted_actions=[rbac.Action.VIEW_FINANCE])
        expected = (403, "permission_denied")
    client, bodies = client_for(actor, world.space, native), []
    with encrypted(world, cold):
        for enabled in (True, False, True):
            switched = disable(world.space, "events") if not enabled else None
            before = snapshot(world)
            with monkeypatch.context() as blocked:
                calls = block_preparation(blocked, world)
                def private_lookup(*args, **kwargs):
                    calls.append("private-file-lookup")
                    raise AssertionError("File disclosure must precede private file projection")
                blocked.setattr(StageFormAsset.objects, "select_related", private_lookup)
                for missing in (False, True):
                    with no_writes(http=True):
                        denied = download(world, client, asset_id=world.asset.pk + (999999 if missing else 0), revision=revision)
                    assert response_pair(denied) == expected, denied.data
                    bodies.append(denied.json())
                assert calls == [] and snapshot(world) == before and world.signed == []
            if switched:
                restore(world.space, *switched)
    assert bodies == [bodies[0]] * 6
