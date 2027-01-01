"""Round 30 shard 08 (decisions 627, 760, 1012): asset retention, certificate render claim, application review and sponsor consent, on the suites' own worlds.

* ``submissions.retention_jobs.cleanup_asset``  (``tests/events/programme/uploads/test_retained_recovery.py`` world: participant asset, pool reservation, in-memory S3) terminal bytes are removed only from
  ``upload_not_after + 1 minute`` (before it: deferred, ``next_attempt_at`` set to that instant); a removal re-checks absence 360 elapsed minutes later
* ``tasks_assets.sweep_asset_retention_task``  an event whose ``ends_at <= now`` and has no retention anchor gets the ``fallback`` anchor ``= ends_at``, expiry ``ends_at + 365 elapsed days``
* ``certificates.lifecycle._claim_render``  (``test_certificate_render_races.py`` world) a ``rendering`` claim is stale, and may be re-claimed, from ``render_started_at + 5 minutes`` (inclusive)
* ``hackathons.review_workflow.submit``  (``tests/events/programme/admission/test_support`` doubles, copied world) a review assignment survives a resubmission only while ``assigned_at >= answers_changed_at``
* ``judging.sponsor_consent_workflow.require_effective_for_asset``  (``test_live_consent.setup_live`` doubles) an asset or consent expiring at ``E`` answers 410 from ``E`` (strict ``expires_at <= now``)
* ``beat::...tasks_assets.sweep_asset_work_task``  credited through ``due_work_ids`` / ``cleanup_asset`` / ``AssetJob.run`` (see shard 05 ``credited``)
* ``services_clone._duplicate_fenced``  (``tests/events/test_lane_b_clone.py`` world) a series copy's occurrence key carries the source's LOCAL start in the series zone (New York), across DST
"""
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from datetime import time, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings as django_settings
from django.utils import timezone

from tests.census.round11_r30_05_census_D04 import credited
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)
DAY = timedelta(days=1)


def _normal():
    from apps.backup.models import DeploymentRecoveryState
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal"})


def cleanup(case, patch):
    from django.db import transaction
    from apps.events.submissions.models_assets import EventAssetUsage, HackathonParticipantAsset, SubmissionAssetWork
    from apps.events.submissions.retention_jobs import cleanup_asset
    from apps.events.submissions.storage import EventAssetStorage
    from apps.makerspaces.storage_events_programme import EventAssetStoragePool
    from tests.events.programme.uploads.fake_storage import FakeS3
    from tests.events.ticketing_helpers import account, event_space, open_event
    _normal()
    opened = case.bounds[1]
    user, event, ident = account("r30a-" + uuid4().hex[:8]), open_event(event_space("r30a-" + uuid4().hex[:8])), uuid4()
    asset = HackathonParticipantAsset.objects.create(
        event=event, member=user, uploaded_by=user, public_id=ident, kind="resume", extension="pdf", subtype="pdf", original_filename="resume.pdf",
        declared_mime="application/pdf", declared_bytes=80, effective_cap=100, reserved_bytes=80, object_key=f"final/{ident}", staging_key=f"staging/{ident}",
        verification_key=f"verification/{ident}", upload_not_after=opened)
    asset.state, asset.expired_at = "aborted", timezone.now()
    asset.save(update_fields=["state", "expired_at"])
    EventAssetUsage.objects.create(event=event, reserved_bytes=80)
    SubmissionAssetWork.objects.create(participant_asset=asset)
    with transaction.atomic():
        EventAssetStoragePool().apply_locked(event=event, asset_uuid=asset.public_id, operation="reserve", bytes=80)
    fake = FakeS3()
    for name in (asset.object_key, asset.staging_key, asset.verification_key):
        fake.put_object(Bucket="private", Key=name, Body=b"owned")
    storage = EventAssetStorage(fake, fake, "private")
    for at, ran in ((opened + MINUTE - EDGE, False), (opened + MINUTE, True)):
        freeze(patch, at)
        assert cleanup_asset(asset_id=asset.pk, participant=True, storage=storage) is ran, (case.name, at)
        asset.refresh_from_db()
        work = SubmissionAssetWork.objects.get(participant_asset=asset)
        if ran:
            assert asset.deleted_at == at and (work.state, work.next_attempt_at) == ("verify_absence", at + 360 * MINUTE), (case.name, at)
        else:
            assert asset.deleted_at is None and work.next_attempt_at == opened + MINUTE, (case.name, at)


def retention(case, patch):
    from apps.events.models import Event
    from apps.events.submissions.models_assets import EventAssetUsage
    from apps.events.tasks_assets import sweep_asset_retention_task
    from tests.events.ticketing_helpers import event_space, open_event
    _normal()
    end = case.bounds[1]
    event = open_event(event_space("r30t-" + uuid4().hex[:8]))
    Event.objects.filter(pk=event.pk).update(starts_at=end - 2 * HOUR, ends_at=end)
    usage = EventAssetUsage.objects.create(event=event)
    for at, anchored in ((end - EDGE, False), (end, True)):
        freeze(patch, at)
        assert sweep_asset_retention_task() == 1, (case.name, at)
        usage.refresh_from_db()
        wanted = (end, "fallback", end + 365 * DAY) if anchored else (None, "", None)
        assert (usage.retention_anchor, usage.retention_anchor_kind, usage.expires_at) == wanted, (case.name, at)


def claim_render(case, patch):
    from apps.events.certificates.issuance import create_for_subject_locked
    from apps.events.certificates.lifecycle import _claim_render
    from apps.events.certificates.preparation import prepare_issuance
    from apps.events.credentials.boundary import event_command
    from apps.events.exceptions import EventInvalidTransition
    from apps.events.models_certificates import EventAttendanceCertificate
    from tests.events.checkin_helpers import make_event, make_member, make_space, register
    space = make_space("r30k-" + uuid4().hex[:8])
    event, member = make_event(space), make_member(space)
    registration = register(event, member, status="attended")
    prepared = prepare_issuance(event.pk, [{"subject_kind": "registration", "subject_id": registration.pk}])
    with event_command(event.pk, account_ids=prepared.account_ids, revalidate=prepared.revalidate) as (locked, _):
        row = create_for_subject_locked(locked, subject_kind="registration", subject_id=registration.pk, prepared=prepared)
    assert _claim_render(row.pk).render_attempts == 1
    started = case.bounds[1]
    EventAttendanceCertificate.objects.filter(pk=row.pk).update(render_started_at=started)
    for at, stale in ((started + 5 * MINUTE - EDGE, False), (started + 5 * MINUTE, True)):
        freeze(patch, at)
        if stale:
            claimed = _claim_render(row.pk)
            assert (claimed.render_attempts, claimed.render_started_at) == (2, at), (case.name, at)
        else:
            with pytest.raises(EventInvalidTransition):
                _claim_render(row.pk)


def review_submit(case, patch):
    from apps.events import event_authority
    from apps.events.hackathons import admission_ports, admission_transactions
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_models import HackathonApplication, HackathonCocRevision, HackathonConfig
    from apps.events.hackathons.admission_ports import AdmissionIntegrations
    from apps.events.hackathons.review_models import ApplicationReviewAssignment
    from apps.events.hackathons.review_workflow import submit
    from apps.events.models import Event
    from tests.events.programme.admission.test_support import Bridge, Forms, cmd, submitted
    from tests.events.ticketing_helpers import account, event_space, open_event
    patch.setattr(django_settings, "PII_ENCRYPTION_ENABLED", False, raising=False)
    space = event_space("r30p-" + uuid4().hex[:8])
    event = open_event(space, capacity=1)
    owner, other = account("r30p-o" + uuid4().hex[:8]), account("r30p-r" + uuid4().hex[:8])
    config = HackathonConfig.objects.create(event=event, enabled=True, review_mode="auto", offer_capacity=2,
                                            application_form={"schema_version": 2, "form_id": "application", "revision": 1, "questions": []})
    HackathonCocRevision.objects.create(event=event, revision=1, body="Be considerate.")

    @contextmanager
    def fences(**kwargs):
        yield
    integrations = AdmissionIntegrations(
        registration=Bridge(), forms=Forms(), fences=fences, lock_event=lambda *, event_id, **kwargs: Event.objects.select_for_update().get(pk=event_id),
        context_gate=lambda **kwargs: None, readiness=lambda **kwargs: "ready", public_profile=lambda **kwargs: None, reviewer_candidates=lambda **kwargs: (),
        subject_conflict=lambda **kwargs: False, has_submission=lambda **kwargs: False, reopen_submission_locked=lambda **kwargs: None,
        enqueue_notice=lambda **kwargs: None, assert_encryption_ready=lambda **kwargs: None,
        event_scopes=lambda *, event_id, account_ids: ((space.pk,), tuple(sorted(set(account_ids)))), default_attendance_required=lambda **kwargs: True,
        upload_policy_supported=lambda **kwargs: True, storage_budget_used=lambda **kwargs: 0, storage_budget_limit=lambda **kwargs: None)
    patch.setattr(admission_ports, "_ports", integrations)
    patch.setattr(admission_transactions, "feature_enabled", lambda *args: True)
    patch.setattr(admission_transactions, "boundary_tenant_write", lambda *args: nullcontext())
    patch.setattr(event_authority, "require", lambda *args: None)
    patch.setattr(event_authority, "get_event", lambda actor, pk, permission, **_more: Event.objects.get(pk=pk))
    world = NS(event=event, owner=owner, other=other, config=config)
    stamp = case.bounds[1]
    for delta, ok in ((-EDGE, True), (timedelta(0), True), (EDGE, False)):
        freeze(patch, stamp)  # auto_now_add: the assignment is stamped exactly at the frozen instant
        app = submitted(world, member=account("r30p-m" + uuid4().hex[:8]), state="submitted")
        assignment = ApplicationReviewAssignment.objects.create(event=event, application=app, reviewer=other)
        HackathonApplication.objects.filter(pk=app.pk).update(answers_changed_at=stamp + delta)
        try:
            row = submit(event_id=event.pk, review_id=assignment.pk, actor=other, data=cmd(assignment.version, recusal_code="known_person"))
            got = row.state
        except ProgrammeError as error:
            got = str(error.detail["code"])
        assert got == ("recused" if ok else "review_subject_changed"), (case.name, delta, got)


def consent(case, patch):
    from apps.events.judging import sponsor_consent_workflow as workflow
    from apps.events.judging.errors import ProgrammeError
    from tests.events.programme.sponsors.test_live_consent import setup_live
    expiry = case.bounds[1]
    ports, row, asset, *_ = setup_live(patch)
    for which in ("asset", "consent"):
        far = expiry + 10 * DAY
        ports.participant_asset.side_effect = None
        ports.participant_asset.return_value = replace(asset, expires_at=expiry if which == "asset" else far)
        row.expires_at = expiry if which == "consent" else far
        for at, refused in ((expiry - EDGE, False), (expiry, True), (expiry + EDGE, True)):
            freeze(patch, at)
            try:
                workflow.require_effective_for_asset(event_id=42, member_id=17, sponsor_id=6, asset_id=301, purpose="recruiting")
                got = None
            except ProgrammeError as error:
                got = error.status_code
            assert got == (410 if refused else None), (case.name, which, at, got)


def clone(case, patch):
    from apps.events.models import Event, EventSeries
    from apps.events.services_clone import duplicate_event
    from tests.events.staff_grant_helpers import grant_fixture
    space, manager, _grantee, source, _grant = grant_fixture()
    series = EventSeries.objects.create(makerspace=space, title="Weekly", recurrence_timezone="America/New_York", dtstart_local_date=case.date,
                                        dtstart_local_time=time(0), recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60)
    Event.objects.filter(pk=source.pk).update(series=series, series_revision=series.revision, series_occurrence_key="original")
    source.refresh_from_db()
    for instant, local in ((case.bounds[0], "T000000"), (case.now, "T233000")):  # New York midnight, and 23:30 on the scenario day
        Event.objects.filter(pk=source.pk).update(starts_at=instant, ends_at=instant + HOUR)
        source.refresh_from_db()
        made = duplicate_event(source, actor=manager, attach_series=True)
        assert made.series_occurrence_key.endswith(":" + f"{case.date:%Y%m%d}" + local), (case.name, instant, made.series_occurrence_key)


CASES = {
    key("events.submissions.retention_jobs", "cleanup_asset"): cleanup,
    key("events.tasks_assets", "sweep_asset_retention_task"): retention,
    key("events.certificates.lifecycle", "_claim_render"): claim_render,
    key("events.hackathons.review_workflow", "submit"): review_submit,
    key("events.judging.sponsor_consent_workflow", "require_effective_for_asset"): consent,
    key("events.services_clone", "_duplicate_fenced"): clone,
    "beat::apps.events.tasks_assets.sweep_asset_work_task": credited(
        "apps.events.tasks_assets.sweep_asset_work_task",
        ("events.submissions.cleanup_schedule:due_work_ids", "events.submissions.retention_jobs:cleanup_asset", "events.submissions.asset_jobs:AssetJob.run")),
}
DATABASE_CASES = {key("events.hackathons.review_workflow", "submit"), key("events.tasks_assets", "sweep_asset_retention_task")}
TRANSACTIONAL_CASES = {key("events.submissions.retention_jobs", "cleanup_asset"), key("events.certificates.lifecycle", "_claim_render"), key("events.services_clone", "_duplicate_fenced")}
