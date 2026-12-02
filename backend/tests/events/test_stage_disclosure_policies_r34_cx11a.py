"""Passing the early union never grants the other file disclosure policy."""
from types import SimpleNamespace

import pytest

from apps.accounts import rbac
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import resolve_participant
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.makerspaces.models import MakerspaceMembership, MembershipAdditionalRole
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.accounts.account_factories import make_staff
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, snapshot,  # noqa: F401
)
from tests.events.staged_forms.conftest import definition
from tests.events.staged_forms.test_inline_submission import outer
from tests.events.staged_forms.test_uploads import create_file
from tests.events.test_stage_staff_download_r34_cx11a import download, submit
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def private_question(world):
    row = definition(world.env, key="private-file-r34", questions=[{
        "id": "file", "type": "file", "label": "Private file", "required": True, "sensitive": True,
        "file": {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 10485760}}])
    with outer(world.env) as (event, locks):
        assignment = activate_locked(definition=row,
            subject=resolve_participant(event=event, owner_id=world.owner.pk), locks=locks)
    created = create_file(world.env, row, assignment)
    world.row, world.assignment, world.response = row, assignment, assignment.response
    world.asset = StageFormAsset.objects.get(pk=created["asset_id"])
    world.signed.clear()


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("sensitive", [False, True], ids=["organizer-file", "finance-file"])
def test_organizer_plus_audit_may_download_only_organizer_files(stage_owner_world, native, sensitive, monkeypatch):
    world = stage_owner_world
    if sensitive:
        private_question(world)
    submit(world, native)
    actor = make_staff(world.space, username="r34-organizer", role_slug="event_manager")
    membership = MakerspaceMembership.staff_tracks.get(user=actor, makerspace=world.space)
    MembershipAdditionalRole.objects.create(membership=membership, role=world.space.roles.get(slug="inventory_manager"))
    assert rbac.can(actor, rbac.Action.MANAGE_EVENTS, world.space.pk)
    assert rbac.can(actor, rbac.Action.VIEW_AUDIT, world.space.pk)
    assert not rbac.can(actor, rbac.Action.VIEW_FINANCE, world.space.pk)
    client, reads = client_for(actor, world.space, native), []
    def read_range(locator, *, start, length, timeout_seconds):
        reads.append((locator.key, start, length, timeout_seconds))
        return b"x" * length
    monkeypatch.setattr("apps.events.staged_forms.storage.storage",
        lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
    before = snapshot(world)
    with no_writes(http=True):
        result = download(world, client)
        assert response_pair(result) == ((403, "finance_required") if sensitive else (200, None))
        if not sensitive:
            assert b"".join(result.streaming_content) == b"x" * world.asset.expected_bytes
    assert reads == ([] if sensitive else [(world.asset.object_key, 0, world.asset.expected_bytes, 2)])
    assert snapshot(world) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("sensitive", [False, True], ids=["organizer-file", "finance-file"])
def test_finance_delegate_does_not_gain_organizer_or_native_authority(stage_owner_world, native, sensitive, monkeypatch):
    world = stage_owner_world
    if sensitive:
        private_question(world)
    submit(world, native)
    actor = make_staff(world.space, username="r34-finance", role_slug="inventory_manager")
    organization = Organization.objects.create(name="Finance delegates", slug="r34-finance")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=world.space, relationship="affiliate")
    OrganizationMembership.objects.create(organization=organization, user=actor, granted_actions=[rbac.Action.VIEW_FINANCE])
    assert rbac.can(actor, rbac.Action.VIEW_FINANCE, world.space.pk)
    assert not rbac.can(actor, rbac.Action.MANAGE_EVENTS, world.space.pk)
    client, reads = client_for(actor, world.space, native), []
    def read_range(locator, *, start, length, timeout_seconds):
        reads.append((locator.key, start, length, timeout_seconds))
        return b"x" * length
    monkeypatch.setattr("apps.events.staged_forms.storage.storage",
        lambda: SimpleNamespace(bucket="test-private", read_range=read_range))
    before = snapshot(world)
    allowed = sensitive and not native
    with no_writes(http=True):
        result = download(world, client)
        assert response_pair(result) == ((200, None) if allowed else (403, "permission_denied"))
        if allowed:
            assert b"".join(result.streaming_content) == b"x" * world.asset.expected_bytes
    assert reads == ([(world.asset.object_key, 0, world.asset.expected_bytes, 2)] if allowed else [])
    assert snapshot(world) == before
