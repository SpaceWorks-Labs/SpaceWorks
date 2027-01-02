"""R20: the real admission callback repeats live owner eligibility before keys."""
import pytest

from apps.core.lock_order import makerspace_write_boundary
from apps.events import services_capabilities
from apps.events.models import EventCommandReceipt, EventRegistration
from apps.events.staged_forms import views_member
from apps.makerspaces.models import MakerspaceMembership
from tests.events.stage_owner_support_r33_cx11a import (
    stage_env, stage_upload, stage_owner_world, snapshot, encrypted, block_preparation,  # noqa: F401
    request, command_body, assert_same_result,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("operation", ["file-create", "file-complete", "file-delete", "response-draft"])
@pytest.mark.parametrize("saved", [False, True], ids=["fresh", "saved-receipt"])
# A membership holds only `active` or `revoked` (accounts_validate_memberships trigger, migration 0033), so
# "suspended" is not a membership state the database can hold; account suspension is a User state (401).
@pytest.mark.parametrize("loss", ["revoked", "participation"])
def test_stage_owner_loss_at_preparation_admission_preserves_every_row_and_restores_once(
        stage_owner_world, native, cold, operation, saved, loss, monkeypatch):
    world = stage_owner_world
    client, body = member_client(world.owner, native), command_body(world, operation)
    first = request(world, client, operation, body=body) if saved else None
    status = 201 if operation == "file-create" else 202 if operation == "file-complete" else 200
    if first:
        assert response_pair(first) == (status, None)
    world.signed.clear()
    original = services_capabilities.admit_capabilities
    hint = views_member.replay_before_prepare
    frozen, attempts, restore_rows = [], [], []

    def lose_standing():
        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            if loss == "participation":
                rows = EventRegistration.objects.filter(event=world.event, member=world.owner)
                restore_rows.extend((EventRegistration, row["pk"], {"status": row["status"]})
                                    for row in rows.values("pk", "status"))
                from apps.events.models import Event
                Event.objects.filter(pk=world.event.pk).update(status="draft")
                rows.update(status="cancelled")
            else:
                MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status=loss)
        frozen.append(snapshot(world))

    def guarded(run, *args, **kwargs):
        lose_standing()
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            attempts.append(calls)
            with no_writes(http=True):
                return run(*args, **kwargs)

    def admission(target, key, **options):
        if key == "staged_forms.transactions.command" and not frozen:
            return guarded(original, target, key, **options)
        return original(target, key, **options)

    def replay_hint(**options):
        return guarded(hint, **options)

    with encrypted(world, cold), monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", admission)
        if saved and operation == "response-draft":
            timing.setattr(views_member, "replay_before_prepare", replay_hint)
        denied = request(world, client, operation, body=body)
        expected = (403, "account_restricted")
        if loss == "participation":
            expected = (409, "applications_closed" if world.env.kind == "hackathon" else "registration_closed")
        assert response_pair(denied) == expected, denied.data
        assert len(frozen) == 1 and attempts == [[]] and snapshot(world) == frozen[0]
        assert world.signed == []
        timing.setattr(services_capabilities, "admit_capabilities", original)
        timing.setattr(views_member, "replay_before_prepare", hint)
        MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status="active")
        from apps.events.models import Event
        Event.objects.filter(pk=world.event.pk).update(status="published")
        for cls, pk, values in restore_rows:
            cls.objects.filter(pk=pk).update(**values)
        receipts = EventCommandReceipt.objects.filter(event=world.event, actor=world.owner).count()
        from apps.audit.models import AuditLog
        action = {"file-create": "event.stage_file.initiated", "file-complete": "event.stage_file.uploaded",
                  "file-delete": "event.stage_file.expired", "response-draft": "event.stage_form.draft_saved"}[operation]
        audits = AuditLog.objects.filter(makerspace=world.space, actor=world.owner, action=action).count()
        restored = request(world, client, operation, body=body)
        assert response_pair(restored) == (status, None), restored.data
        if first:
            assert_same_result(restored.data, first.data)
        assert EventCommandReceipt.objects.filter(event=world.event, actor=world.owner).count() == receipts + int(not saved)
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner, action=action).count() == audits + int(not saved)
        kept = snapshot(world)
        with no_writes(http=True):
            replay = request(world, client, operation, body=body)
        assert response_pair(replay) == (status, None)
        assert_same_result(replay.data, restored.data)
        assert snapshot(world) == kept


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("saved", [False, True], ids=["fresh", "saved-receipt"])
def test_canonical_participation_loss_at_real_draft_admission_refuses_before_keys(
        stage_owner_world, native, saved, monkeypatch):
    from apps.events.models import HackathonApplication
    from apps.audit.models import AuditLog
    world = stage_owner_world
    client, body = member_client(world.owner, native), command_body(world, "draft")
    first = request(world, client, "draft", body=body) if saved else None
    if first:
        assert response_pair(first) == (201, None)
    original, frozen, attempts = services_capabilities.admit_capabilities, [], []
    moved = []

    def lose_participation(target, key, **options):
        if key != "staged_forms.transactions.command" or frozen:
            return original(target, key, **options)
        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            for cls in (EventRegistration, HackathonApplication):
                rows = cls.objects.filter(event=world.event, member=world.owner)
                moved.extend((cls, pk) for pk in rows.values_list("pk", flat=True))
                rows.update(member=world.peer)
        frozen.append(snapshot(world))
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            attempts.append(calls)
            with no_writes(http=True):
                return original(target, key, **options)

    with encrypted(world, False), monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", lose_participation)
        denied = request(world, client, "draft", body=body)
        assert response_pair(denied) == (404, "not_found"), denied.data
        assert len(frozen) == 1 and attempts == [[]] and snapshot(world) == frozen[0]
        timing.setattr(services_capabilities, "admit_capabilities", original)
        for cls, pk in moved:
            cls.objects.filter(pk=pk).update(member=world.owner)
        restored = request(world, client, "draft", body=body)
        assert response_pair(restored) == (201, None), restored.data
        if first:
            assert_same_result(restored.data, first.data)
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
            action="event.stage_form.draft_created").count() == 1
        kept = snapshot(world)
        with no_writes(http=True):
            replay = request(world, client, "draft", body=body)
        assert response_pair(replay) == (201, None) and replay.data == restored.data
        assert snapshot(world) == kept


def test_database_refuses_a_suspended_membership_so_that_loss_cannot_reach_the_engine(stage_owner_world):
    """The unreachable "suspended" loss: accounts_validate_memberships admits only active/revoked."""
    from django.db import DatabaseError, transaction
    world = stage_owner_world
    with pytest.raises(DatabaseError, match="Membership requires a same-tenant built-in role and valid status"):
        with transaction.atomic():
            MakerspaceMembership.objects.filter(pk=world.membership.pk).update(status="suspended")
    world.membership.refresh_from_db()
    assert world.membership.status == "active"
