from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.events.staged_forms import deadlines, milestone_workflow, prefill_provider, reminders, rsvp_reminders
from apps.events.staged_forms import stage_workflow, storage
from apps.events.staged_forms.policy import StagePolicyError
from apps.makerspaces.private_upload_transport import PrivateTransportError
from apps.payments.event_payouts.errors import PayoutError


def test_stage_offsets_are_elapsed_seconds_across_the_repeated_hour():
    zone = ZoneInfo("America/New_York")
    trigger = datetime(2026, 11, 1, 1, 30, tzinfo=zone, fold=0)
    schedule = deadlines.resolve(
        triggered_at=trigger, event_start=trigger, event_end=trigger + timedelta(hours=3),
        opening_mode="trigger", due_mode="after_trigger", due_after_seconds=3600,
    )
    assert schedule.opens_at == datetime(2026, 11, 1, 5, 30, tzinfo=UTC)
    assert schedule.due_at == datetime(2026, 11, 1, 6, 30, tzinfo=UTC)
    assert deadlines.reminder_times(triggered_at=trigger, due_at=schedule.due_at, offsets=[-1800]) == (
        datetime(2026, 11, 1, 6, tzinfo=UTC),
    )


def test_stage_offset_outside_datetime_range_uses_typed_validation():
    latest = datetime.max.replace(tzinfo=UTC)
    with pytest.raises(StagePolicyError) as failure:
        deadlines.resolve(triggered_at=latest, event_start=latest, event_end=latest,
                          opening_mode="trigger", due_mode="after_trigger", due_after_seconds=1)
    assert failure.value.code == "invalid_stage_schedule"


@pytest.mark.parametrize("paused", [True, False])
def test_saved_details_prefill_reports_imported_stage_paused(paused):
    from apps.accounts import account_kind_guards
    from apps.makerspaces.models import MakerspaceMembership

    now = datetime(2026, 7, 1, 12, tzinfo=UTC)
    actor = SimpleNamespace(pk=31)
    event = SimpleNamespace(pk=21, makerspace=object(), makerspace_id=11, starts_at=now,
                            timezone_name="UTC", event_date_revision=1, status="published")
    assignment = SimpleNamespace(
        stage_form=SimpleNamespace(pk=5), opens_at=now - timedelta(hours=1), effective_due_at=now + timedelta(hours=1),
        next_stage_locked_at=None, imported_paused=paused, state="open", registration=None, application=None,
    )
    revision = SimpleNamespace(revision=1, schema={"schema_version": 2, "form_id": "abc", "questions": []})
    response = SimpleNamespace(assignment=assignment, state="draft", form_revision=revision)
    with (
        patch.object(prefill_provider.Event.objects, "select_related") as events,
        patch.object(prefill_provider.User.objects, "get", return_value=actor),
        patch.object(prefill_provider, "require_active_principal"),
        patch.object(account_kind_guards, "require_member_account"),
        patch.object(MakerspaceMembership.objects, "filter") as memberships,
        patch.object(prefill_provider, "require_module"),
        patch.object(prefill_provider, "assert_write_allowed", autospec=True),
        patch.object(prefill_provider, "resolve_owner", return_value=response),
        patch.object(prefill_provider.timezone, "now", return_value=now),
    ):
        events.return_value.get.return_value = event
        memberships.return_value.exclude.return_value.exists.return_value = False
        context = prefill_provider.resolve_context(
            actor_id=actor.pk, selector={"event_id": event.pk, "makerspace_id": event.makerspace_id, "subject_id": 7},
        )
    assert context.locked is paused


def test_shortlist_revalidates_mode_before_returning_a_saved_receipt():
    actor = object()
    event = SimpleNamespace(pk=21)
    ctx = SimpleNamespace(event=event, actor=actor, replay={"id": 21})
    with (
        patch.object(milestone_workflow, "shortlist_permission",
                     side_effect=["manage_registrations", "review_applications"]),
        patch.object(milestone_workflow, "command", return_value=nullcontext(ctx)),
        patch.object(milestone_workflow.event_authority, "require", side_effect=PermissionDenied) as require,
        pytest.raises(PermissionDenied) as error,
    ):
        milestone_workflow.shortlist(event_id=event.pk, actor=actor, data={"participant_ids": [31]})
    require.assert_called_once_with(actor, event, "review_applications")
    assert error.value.status_code == 403
    assert error.value.get_codes() == "permission_denied"


def test_stage_reminder_uses_the_frozen_offset_and_original_trigger():
    now = datetime(2026, 7, 1, 12, tzinfo=UTC)
    row = SimpleNamespace(
        pk=31, due_revision=6, effective_due_at=now + timedelta(hours=1), triggered_at=now - timedelta(hours=2),
        policy_snapshot={"reminder_offsets": [-7200, -86400]}, stage_form=SimpleNamespace(reminder_offsets=[-3600]),
        event=SimpleNamespace(status="published"), opens_at=now, registration=None, application=None,
    )
    schedule = SimpleNamespace(subject=reminders.identity(row), due_at=row.effective_due_at, offset_seconds=-7200)
    with patch.object(reminders.StageFormAssignment.objects, "select_related") as rows:
        rows.return_value.filter.return_value.first.return_value = row
        assert reminders.resolve(object(), schedule, now) is row
        schedule.offset_seconds = -3600
        assert reminders.resolve(object(), schedule, now) is None
        schedule.offset_seconds = -86400
        assert reminders.resolve(object(), schedule, now) is None


def test_disabled_admission_cannot_discover_or_deliver_old_rsvp_reminders():
    now = datetime(2026, 7, 1, 12, tzinfo=UTC)
    row = SimpleNamespace(
        pk=31, decision_revision=6, rsvp_due_at=now + timedelta(hours=1),
        event=SimpleNamespace(status="published", makerspace=object()),
    )
    schedule = SimpleNamespace(subject=rsvp_reminders.identity(row), due_at=row.rsvp_due_at)
    with (
        patch.object(rsvp_reminders, "admission_enabled", return_value=False, autospec=True),
        patch.object(rsvp_reminders.HackathonApplication.objects, "select_related") as rows,
        patch.object(rsvp_reminders.HackathonApplication.objects, "filter") as discovery,
    ):
        rows.return_value.filter.return_value.first.return_value = row
        assert list(rsvp_reminders.discover(row.event.makerspace, now, 5, None)) == []
        discovery.assert_not_called()
        assert rsvp_reminders.resolve(row.event.makerspace, schedule, now) is None


@pytest.mark.parametrize("kind,manager", [("none", False), ("block", True), ("block", False)])
def test_published_stage_can_retire_after_deadline_with_existing_manager_requirements(kind, manager):
    row = Mock(state="published", version=3, missed_action=kind, published_revision_number=None)
    ctx = Mock(replay=None, event=SimpleNamespace(pk=21, version=2, save=Mock()))
    with (
        patch.object(stage_workflow, "command", return_value=nullcontext(ctx)),
        patch.object(stage_workflow.EventStageForm.objects, "select_for_update") as rows,
        patch.object(stage_workflow, "validate_definition", side_effect=StagePolicyError("stage_opening_not_before_due")),
        patch.object(stage_workflow.event_authority, "can_manage_grants", return_value=manager),
    ):
        rows.return_value.get.return_value = row
        if kind == "block" and not manager:
            with pytest.raises(PayoutError) as error:
                stage_workflow.transition(event_id=21, actor=object(), data={}, stage_form_id=8, publish=False)
            assert error.value.status_code == 403
            assert error.value.detail["code"] == "full_manager_required"
            assert row.state == "published"
        else:
            stage_workflow.transition(event_id=21, actor=object(), data={}, stage_form_id=8, publish=False)
            assert row.state == "retired"
            assert row.version == 4


def test_stage_upload_descriptor_matches_the_presigned_expiry():
    now = datetime(2026, 7, 1, 12, tzinfo=UTC)
    request = SimpleNamespace(not_after=now + timedelta(hours=1), staging=SimpleNamespace(key="stage/upload"),
                              generation=2, size_bytes=500, mime="application/pdf")
    signer = Mock()
    signer.generate_presigned_post.return_value = {"url": "https://example.test", "fields": {}}
    adapter = storage.StageStorage(Mock(), signer, "private-test")
    with patch.object(storage, "datetime", SimpleNamespace(now=lambda _tz: now)):
        assert adapter.initialize(request).expires_at == now + timedelta(minutes=15)
        assert signer.generate_presigned_post.call_args.kwargs["ExpiresIn"] == 900
        signer.generate_presigned_post.return_value = {}
        with pytest.raises(PrivateTransportError) as error:
            adapter.initialize(request)
        assert error.value.status == 503
        assert error.value.code == "storage_unavailable"


def test_deadline_reconciliation_does_not_read_imported_assignments():
    from apps.events.staged_forms import lifecycle, transactions
    from apps.events.staged_forms import trigger_service

    event = SimpleNamespace(pk=21)
    owners = (31,)
    with (
        patch.object(transactions, "require_outer"),
        patch.object(trigger_service, "resolve_participant"),
        patch.object(lifecycle, "reconcile_participant_locked"),
        patch.object(stage_workflow.StageFormAssignment.objects, "select_for_update") as rows,
    ):
        rows.return_value.filter.return_value.exclude.return_value.order_by.return_value = ()
        stage_workflow.reconcile_deadlines_locked(event=event, now=datetime.now(UTC),
                                                   locks=SimpleNamespace(account_ids=owners))
        rows.return_value.filter.assert_called_once_with(event=event, owner_member_id__in=owners, imported_paused=False)
