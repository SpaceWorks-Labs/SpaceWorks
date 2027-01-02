import hashlib
import json
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import transaction

from apps.accounts.models import User
from apps.events.hackathons.admission_models import HackathonApplication, HackathonConfig
from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
from apps.events.models import Event
from apps.events.submissions import asset_jobs, deadlines, integrity_jobs
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
from apps.events.submissions.models_stages import StageExtension, SubmissionStage, SubmissionStageEntry
from apps.events.submissions.probing import probe_video
from apps.events.submissions.project_adapter import _stage_answers
from apps.events.submissions.stage_analytics import stage_funnel


@pytest.mark.parametrize("key", ["stage:\u00b2", "stage:" + "9" * 5000, "stage:9223372036854775808"])
def test_malformed_stage_answer_key_is_a_typed_refusal(key):
    with pytest.raises(SubmissionError) as caught:
        _stage_answers(None, key, {})
    assert (caught.value.status_code, caught.value.code) == (400, "invalid_answers")


def test_malformed_video_stream_metadata_is_a_typed_refusal(tmp_path):
    source = tmp_path / "upload.mp4"
    source.touch()

    def runner(*args, stdout, **kwargs):
        stdout.write(json.dumps({"format": {"format_name": "mp4"}, "streams": [None]}).encode())
        return SimpleNamespace(returncode=0)

    with pytest.raises(SubmissionError) as caught:
        probe_video(source, sandbox_command=("fake-probe",), run=runner)
    assert (caught.value.status_code, caught.value.code) == (400, "invalid_video")


def test_asset_job_reuses_validated_original_digest_for_canonical_image(monkeypatch):
    original, canonical = b"original", b"canonical image"
    original_digest = hashlib.sha256(original).hexdigest()
    canonical_digest = hashlib.sha256(canonical).hexdigest()
    verification = object()
    asset = SimpleNamespace(pk=3, state="validating", claim="a", generation=1, extension="png", version=1,
                            kind="images", subtype="png", effective_cap=1024, object_key="final",
                            expired_at=None, reserved_bytes=1024)
    work = SimpleNamespace()
    context = SimpleNamespace(event=SimpleNamespace(makerspace=object()), group_caps={})
    calls = []

    def digest(value):
        assert value is verification
        calls.append(value)
        return original_digest

    def promote(storage, *, source, target_key, sha256, canonical_bytes, mime):
        assert source is verification
        assert (sha256, canonical_bytes) == (canonical_digest, canonical)
        return SimpleNamespace(size=len(canonical), version_id="v1")

    storage = SimpleNamespace(reader=lambda value: SimpleNamespace(chunks=lambda: [original]), digest=digest)
    job = asset_jobs.AssetJob(actor=None, event_id=1, team_id=2, asset_id=3, participant=False, storage=storage)
    monkeypatch.setattr(job, "edit", lambda callback, *, acquire=False, publish=False: callback(asset, work, context))
    monkeypatch.setattr(job, "_verification", lambda row: verification)
    monkeypatch.setattr(asset_jobs, "validate_upload", lambda *args, **kwargs: (
        SimpleNamespace(mime="image/png", manifest=[], subtype="png"), SimpleNamespace(checker="image", group="images")
    ))
    monkeypatch.setattr(asset_jobs, "canonical_image", lambda raw, **kwargs: canonical)
    monkeypatch.setattr(asset_jobs, "scan", lambda *args, **kwargs: SimpleNamespace(status="clean", backend="clamav", version="1"))
    monkeypatch.setattr(asset_jobs, "promote", promote)
    monkeypatch.setattr(asset_jobs, "manifest_json", lambda value: value)
    monkeypatch.setattr(asset_jobs, "record", lambda *args, **kwargs: None)
    monkeypatch.setattr(asset_jobs, "usage_locked", lambda ctx: SimpleNamespace(expires_at=None))
    monkeypatch.setattr(asset_jobs, "reserve_canonical_difference", lambda *args, **kwargs: None)
    monkeypatch.setattr(asset_jobs, "charge", lambda *args: None)
    monkeypatch.setattr(asset_jobs, "boundary", lambda: SimpleNamespace(storage_pool_locked=lambda **kwargs: None))

    assert job.run(scan_options={}) == {"asset_id": 3, "state": "ready"}
    assert calls == [verification]
    assert (asset.original_sha256, asset.sha256) == (original_digest, canonical_digest)


def test_amendment_uses_the_resolved_stage_even_if_the_active_stage_rejects_the_patch(monkeypatch):
    from apps.events.submissions import stage_runtime, stage_submit, workflow
    from apps.events.submissions.notifications import enqueue_locked

    now = datetime(2026, 6, 1, tzinfo=UTC)
    stage = SimpleNamespace(pk=6)
    project = SimpleNamespace(pk=1, event_id=4, current_snapshot_id=3, state="submitted", version=2, save=Mock())
    actor = SimpleNamespace(pk=10)
    context = SimpleNamespace(event=SimpleNamespace(pk=4, makerspace=object()), leader_id=12)
    port = Mock()
    port.locked.return_value = nullcontext(context)
    port.receipt.return_value = None
    manager = Mock()
    manager.get_or_create.return_value = project, False
    manager.select_for_update.return_value.get.return_value = project
    monkeypatch.setattr(HackathonSubmission, "objects", manager)
    monkeypatch.setattr(workflow, "boundary", lambda: port)
    monkeypatch.setattr(stage_runtime, "team_cutoff", lambda context: now)
    monkeypatch.setattr(stage_submit, "resolve", lambda *args: (stage, False, None))
    incompatible = Mock(side_effect=SubmissionError("submission_files_disabled"))
    monkeypatch.setattr(stage_submit, "check_draft", incompatible)
    snapshot = Mock(return_value=(False, 7))
    monkeypatch.setattr(workflow, "_snapshot", snapshot)
    monkeypatch.setattr(workflow, "record", Mock())
    monkeypatch.setattr("apps.events.submissions.notifications.enqueue_locked", Mock(spec=enqueue_locked))

    result = workflow.command(actor=actor, event_id=4, team_id=8, operation_id=uuid4(), expected_version=2,
                              action="amend", data={"reason": "Staff correction", "patch": {"asset_ids": [9]}}, now=now)

    assert (project.asset_ids, result["version"], result["state"]) == ([9], 3, "submitted")
    incompatible.assert_not_called()
    snapshot.assert_called_once_with(actor, project, context, port, now, False, "Staff correction",
                                    stage=stage, extension=None)


def submitted_project(env, name, *, event=None):
    event = event or env.event
    leader = env.owner  # one person leads one active team, so a later team gets its own leader
    if HackathonTeamMember.objects.filter(event=event, member=env.owner, state="active").exists():
        leader = User.objects.create_user(username=f"lead-{name}-{uuid4().hex[:6]}", account_kind="member")
    application = HackathonApplication.objects.create(event=event, member=leader)
    with transaction.atomic():  # the leader guard is checked at commit
        team = HackathonTeam.objects.create(event=event, leader=leader, name=name, normalized_name=name)
        HackathonTeamMember.objects.create(event=event, team=team, application=application, member=leader,
                                           creator=leader, state="active")
    project = HackathonSubmission.objects.create(event=event, team=team)
    snapshot = SubmissionSnapshot.objects.create(submission=project, sequence=1, submitted_by=env.owner,
                                                 project={}, content_sha256="a" * 64)
    project.state, project.current_snapshot = "submitted", snapshot
    project.save(update_fields=["state", "current_snapshot"])
    return project


@pytest.mark.django_db(transaction=True)
def test_deadline_batch_reaches_a_due_team_behind_an_extended_team(stage_env, monkeypatch):
    env = stage_env
    extended = submitted_project(env, "extended")
    due = submitted_project(env, "due")
    stage = SubmissionStage.objects.create(event=env.event, name="Demo", position=1,
                                           deadline=env.now - timedelta(days=1))
    StageExtension.objects.create(stage=stage, team=extended.team, until=env.now + timedelta(days=1), reason="Extension")

    @contextmanager
    def locked(*, team_id, **kwargs):
        from django.db import transaction
        with transaction.atomic():
            yield SimpleNamespace(event=env.event, team_id=team_id)

    monkeypatch.setattr(deadlines, "boundary", lambda: SimpleNamespace(locked=locked))
    monkeypatch.setattr("apps.events.submissions.notifications.enqueue_locked", lambda **kwargs: None)
    assert deadlines.lock_event_submissions(event_id=env.event.pk, now=env.now, limit=1) == 0
    assert deadlines.lock_event_submissions(event_id=env.event.pk, now=env.now, limit=1) == 1
    extended.refresh_from_db()
    due.refresh_from_db()
    assert (extended.state, due.state, due.locked_at) == ("submitted", "locked", stage.deadline)


@pytest.mark.django_db(transaction=True)
def test_future_kickoffs_do_not_consume_integrity_batch(stage_env):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck

    env = stage_env
    HackathonConfig.objects.get_or_create(event=env.event, defaults={"enabled": True})
    project = submitted_project(env, "future")
    SubmissionSnapshot.objects.bulk_create([
        SubmissionSnapshot(submission=project, sequence=sequence, submitted_by=env.owner,
                           project="{}", content_sha256="a" * 64) for sequence in range(2, 201)
    ])

    event = Event.objects.create(makerspace=env.space, title="Earlier kickoff", status="published",
                                 starts_at=env.now - timedelta(hours=1), ends_at=env.event.ends_at)
    HackathonConfig.objects.create(event=event, enabled=True)
    earlier = submitted_project(env, "earlier", event=event).current_snapshot_id
    assert integrity_jobs.enqueue_checks(env.space, env.now) == 1
    assert list(SubmissionIntegrityCheck.objects.values_list("snapshot_id", flat=True)) == [earlier]
    assert integrity_jobs.enqueue_checks(env.space, env.now) == 0


@pytest.mark.django_db(transaction=True)
def test_stage_funnel_counts_current_entries_and_advancement(stage_env):
    env = stage_env
    first = SubmissionStage.objects.create(event=env.event, name="Qualify", position=1)
    second = SubmissionStage.objects.create(event=env.event, name="Demo", position=2)
    advanced = submitted_project(env, "advanced")
    wait = submitted_project(env, "wait")
    SubmissionStageEntry.objects.create(stage=first, submission=advanced,
                                         current_snapshot=advanced.current_snapshot, triage="eligible")
    SubmissionStageEntry.objects.create(stage=first, submission=wait)
    snapshot = SubmissionSnapshot.objects.create(submission=advanced, sequence=2, submitted_by=env.owner,
                                                 project={}, content_sha256="b" * 64)
    SubmissionStageEntry.objects.create(stage=second, submission=advanced, current_snapshot=snapshot)

    assert [(r["submitted"], r["eligible"], r["advanced"]) for r in stage_funnel(env.event)] == [
        (1, 1, 1), (1, 0, None),
    ]


def test_stage_plan_rejects_repeated_rows_before_they_can_be_written():
    from apps.events.submissions.stage_rules import check_plan

    now = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(SubmissionError) as caught:
        check_plan(SimpleNamespace(ends_at=now + timedelta(days=2)), [
            {"id": 12, "deadline": now}, {"id": 12, "deadline": now + timedelta(days=1)},
        ])
    assert (caught.value.status_code, caught.value.code, caught.value.extra) == (
        400, "invalid_stage", {"stage": "2", "reason": "duplicate_stage_id"},
    )


def test_required_stage_field_does_not_accept_whitespace():
    from apps.events.submissions.stage_submit import _answers

    stage = SimpleNamespace(pk=12, custom_fields=[{"type": "short_text", "key": "reason", "required": True}])
    with pytest.raises(SubmissionError) as caught:
        _answers(stage, SimpleNamespace(form_answers={"stage:12": {"reason": "  \t "}}))
    assert (caught.value.status_code, caught.value.code, caught.value.extra) == (
        400, "submission_field_required", {"fields": ["reason"]},
    )


def test_first_stage_status_agrees_with_the_submit_window(monkeypatch):
    from apps.events.submissions import stage_runtime

    monkeypatch.setattr(stage_runtime, "shortlist_applied", lambda stage: False)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    stage = SimpleNamespace(position=1, opens_at=now + timedelta(days=1), deadline=now + timedelta(days=2),
                            grace_minutes=0, late_policy="reject")
    assert stage_runtime.window_open(stage, None, None, now)
    assert stage_runtime.window_status(stage, None, None, now) == "open"
    stage.position = 2
    assert not stage_runtime.window_open(stage, None, None, now)
    assert stage_runtime.window_status(stage, None, None, now) == "upcoming"


def test_deadline_warning_marks_the_exact_local_hour_only():
    from apps.events.submissions.stage_projection import deadline_warning

    event = SimpleNamespace(timezone_name="Asia/Kolkata")
    noon = datetime(2026, 1, 1, 6, 30, tzinfo=UTC)
    assert deadline_warning(event, SimpleNamespace(deadline=noon)) == "ambiguous_deadline_time"
    assert deadline_warning(event, SimpleNamespace(deadline=noon + timedelta(seconds=1))) is None


def test_snapshot_asset_port_checks_type_before_uniqueness():
    from apps.events.submissions.snapshot_assets import require_ready_for_snapshot

    with pytest.raises(SubmissionError) as caught:
        require_ready_for_snapshot(asset_ids=([],), owner_team_id=1, event_id=1)
    assert (caught.value.status_code, caught.value.code) == (400, "invalid_assets")


def test_after_deadline_integrity_does_not_store_a_malformed_digest():
    from apps.events.submissions.stage_integrity import check_after

    http = SimpleNamespace(get_json=lambda *args, **kwargs: [{"sha": "z" * 40}])
    with pytest.raises(SubmissionError) as caught:
        check_after(repo_url="https://github.com/example/project", deadline=datetime(2026, 1, 1, tzinfo=UTC), http=http)
    assert (caught.value.status_code, caught.value.code) == (503, "integrity_provider_unavailable")


@pytest.mark.django_db(transaction=True)
def test_shortlist_evidence_requires_current_eligible_work(stage_env):
    from apps.events.submissions.models_stages import StageShortlist, StageShortlistAnnouncement, StageShortlistEntry
    from apps.events.submissions.stage_evidence import submission_evidence

    env = stage_env
    project = submitted_project(env, "shortlisted")
    snapshot = SubmissionSnapshot.objects.create(submission=project, sequence=2, submitted_by=env.owner,
                                                 sealed_member_ids=[env.owner.pk], project={}, content_sha256="b" * 64)
    stage = SubmissionStage.objects.create(event=env.event, name="Qualify", position=1, shortlist_after=True)
    entry = SubmissionStageEntry.objects.create(stage=stage, submission=project, current_snapshot=snapshot,
                                               triage="eligible")
    shortlist = StageShortlist.objects.create(event=env.event, stage=stage, selection="manual", fingerprint="a" * 64)
    StageShortlistEntry.objects.create(shortlist=shortlist, submission=project, snapshot=snapshot)
    StageShortlistAnnouncement.objects.create(event=env.event, shortlist=shortlist, published_at=env.now)
    query = dict(event=env.event, owner_id=env.owner.pk, mode="shortlisted_at", position=1)
    assert submission_evidence(**query) == snapshot.pk
    entry.triage = "ineligible"
    entry.save(update_fields=["triage"])
    assert submission_evidence(**query) is None
