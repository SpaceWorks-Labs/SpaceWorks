"""Standalone submit repeats owner admission at its independent prepare engine."""
from uuid import uuid4

import pytest

from apps.accounts.saved_details import subject_binding
from apps.accounts.saved_details.models import SavedDetailUpdateIntent
from apps.audit.models import AuditLog
from apps.encryption import account_services
from apps.encryption.models import AccountPiiKey, MakerspaceEncryptionKey
from apps.core.lock_order import makerspace_write_boundary
from apps.events import services_capabilities
from apps.events.models import Event, EventCommandReceipt, EventRegistration
from apps.events.staged_forms import prefill_provider, response_workflow
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import resolve_participant
from apps.makerspaces.models import MakerspaceMembership
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, snapshot, encrypted, block_preparation,  # noqa: F401
    request, assert_same_result,
)
from tests.events.staged_forms.conftest import definition, payload
from tests.events.staged_forms.test_inline_submission import outer
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
# "suspended" membership and "ownership" loss are unreachable at the engine because the database refuses the
# states themselves; the two tests below assert exactly that guarantee (nothing is skipped or loosened).
@pytest.mark.parametrize("loss", ["revoked", "participation"])
def test_standalone_profile_submit_rechecks_owner_at_real_prepare_then_saves_once(
        stage_owner_world, native, cold, loss, monkeypatch):
    world = stage_owner_world
    row = definition(world.env, key="profile-r34", questions=[{
        "id": "name", "type": "short_text", "label": "Name", "required": True, "profile_field_key": "name"}])
    with outer(world.env) as (event, locks):
        assignment = activate_locked(definition=row,
            subject=resolve_participant(event=event, owner_id=world.owner.pk), locks=locks)
    world.row, world.assignment, world.response = row, assignment, assignment.response
    data = {key: value for key, value in payload(row, answers={"name": "Maker"},
        save_choices={"name": True}, saved_detail_versions={"name": 0}).items() if key != "stage_form_id"}
    data.update(operation_id=str(uuid4()), expected_version=world.response.version,
                expected_assignment_version=assignment.version)
    client = member_client(world.owner, native)
    monkeypatch.setattr(subject_binding, "_provider", prefill_provider)
    if cold:
        account_services.prepare_account_key(world.owner.pk)
    assert AccountPiiKey.objects.filter(user=world.owner).count() == int(cold)
    assert SavedDetailUpdateIntent.objects.filter(user=world.owner).count() == 0
    original, frozen, attempts = services_capabilities.admit_capabilities, [], []

    def admission(target, key, **options):
        if key != "staged_forms.response_workflow.prepare" or frozen:
            return original(target, key, **options)
        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            if loss == "participation":
                Event.objects.filter(pk=world.event.pk).update(status="draft")
                EventRegistration.objects.filter(event=world.event, member=world.owner).update(status="cancelled")
            elif loss == "ownership":
                type(world.response).objects.filter(pk=world.response.pk).update(owner_member=world.peer)
            else:
                MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status=loss)
        frozen.append(snapshot(world))
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            attempts.append(calls)
            def forbidden(*args, **kwargs):
                calls.append("private-or-account-preparation")
                raise AssertionError("Refused standalone submit reached preparation")
            for name in ("schema_context", "validate_submission", "prepare_saved_detail_intent"):
                blocked.setattr(response_workflow, name, forbidden)
            for name in ("prepare_account_key", "get_account_key", "get_broker"):
                blocked.setattr(account_services, name, forbidden)
            # Authentication has already finished at this engine boundary.
            with no_writes():
                return original(target, key, **options)

    with encrypted(world, cold), monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", admission)
        denied = request(world, client, "response-submit", body=data)
        expected = (403, "account_restricted")
        if loss == "ownership":
            expected = (404, "not_found")
        elif loss == "participation":
            expected = (409, "applications_closed" if world.env.kind == "hackathon" else "registration_closed")
        assert response_pair(denied) == expected, denied.data
        assert len(frozen) == 1 and attempts == [[]] and snapshot(world) == frozen[0]
        assert world.signed == []
        timing.setattr(services_capabilities, "admit_capabilities", original)
        MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status="active")
        Event.objects.filter(pk=world.event.pk).update(status="published")
        EventRegistration.objects.filter(event=world.event, member=world.owner).update(status="registered")
        type(world.response).objects.filter(pk=world.response.pk).update(owner_member=world.owner)
        audits = list(AuditLog.objects.order_by("pk").values_list("action", flat=True))
        receipts = EventCommandReceipt.objects.filter(event=world.event).count()
        restored = request(world, client, "response-submit", body=data)
        assert response_pair(restored) == (200, None), restored.data
        world.response.refresh_from_db()
        assert (world.response.state, world.response.version) == ("submitted", 2)
        assert world.response.submitted_revisions.count() == 1
        intent = SavedDetailUpdateIntent.objects.get(user=world.owner)
        assert (str(intent.pk), str(intent.operation_uuid), intent.event_id, intent.subject_kind,
                intent.subject_id, intent.state, intent.chosen_fields, intent.base_versions) == (
            restored.data["save_intent"], data["operation_id"], world.event.pk, "stage_response",
            world.response.pk, "pending", ["name"], {"name": 0})
        effects = ([] if cold else ["account_pii.key_preparation_claimed", "account_pii.key_created", "encryption.dek_created"])
        effects += ["account.saved_detail_intent_created", "event.stage_form.submitted"]
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)) == audits + effects
        submitted = AuditLog.objects.get(action="event.stage_form.submitted", target_id=str(world.response.pk))
        assert (submitted.actor_id, submitted.makerspace_id, submitted.meta) == (
            world.owner.pk, world.space.pk, {"assignment_id": assignment.pk,
                "revision_id": world.response.current_submitted_revision_id, "new_state": "submitted"})
        saved_audit = AuditLog.objects.get(action="account.saved_detail_intent_created", target_id=str(intent.pk))
        assert (saved_audit.actor_id, saved_audit.makerspace_id, saved_audit.meta) == (world.owner.pk, None, {"fields": ["name"]})
        assert AccountPiiKey.objects.filter(user=world.owner, version=1, status="active").count() == 1
        assert MakerspaceEncryptionKey.objects.filter(makerspace=world.space, version=1, status="active").count() == 1
        assert EventCommandReceipt.objects.filter(event=world.event).count() == receipts + 1
        kept = snapshot(world)
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            with no_writes(http=True):
                replay = request(world, client, "response-submit", body=data)
            assert calls == []
        assert response_pair(replay) == (200, None)
        assert_same_result(replay.data, restored.data)
        assert snapshot(world) == kept and world.signed == []


def test_database_refuses_a_suspended_membership_so_that_loss_cannot_reach_the_engine(stage_owner_world):
    """accounts_validate_memberships admits only active/revoked: "suspended" cannot be stored (suspension is a User state)."""
    from django.db import DatabaseError, transaction
    world = stage_owner_world
    with pytest.raises(DatabaseError, match="Membership requires a same-tenant built-in role and valid status"):
        with transaction.atomic():
            MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status="suspended")
    world.membership.refresh_from_db()
    assert world.membership.status == "active"


def test_database_refuses_reassigning_a_response_owner_so_ownership_cannot_be_lost(stage_owner_world):
    """events_stageformresponse_rg_guard: a response's owner must equal its assignment's owner, so a row update cannot move it."""
    from django.db import DatabaseError, transaction
    world = stage_owner_world
    row = definition(world.env, key="owner-r34", questions=[{"id": "name", "type": "short_text", "label": "Name", "required": True}])
    with outer(world.env) as (event, locks):
        assignment = activate_locked(definition=row,
            subject=resolve_participant(event=event, owner_id=world.owner.pk), locks=locks)
    response = assignment.response
    with pytest.raises(DatabaseError, match="owner mismatch"):
        with transaction.atomic():
            type(response).objects.filter(pk=response.pk).update(owner_member=world.peer)
    response.refresh_from_db()
    assert response.owner_member_id == world.owner.pk
