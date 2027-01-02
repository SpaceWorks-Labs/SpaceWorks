"""Real GitHub adapters and persistence boundaries retain disabled integrity work."""
from contextlib import ExitStack, contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import services_write_boundary
from apps.events.models_r2_l2 import SubmissionIntegrityCheck
from apps.events.submissions import integrity_jobs, stage_integrity
from apps.events.submissions.integrity_http import GitHubHttp
from apps.events.submissions.models_projects import SubmissionSnapshot, SubmissionLink, SnapshotLink, SubmissionIntegrityFlag
from apps.events.submissions.models_stages import SubmissionStage, SnapshotStage
from apps.makerspaces.guards import SurfaceOff
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_submission_preparation_order_r15_cx11a import submission_world, block_preparation, no_custody
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def seed_checks(world, stage, settings):
    space, event, owner, _, _, project, _ = world
    now = timezone.now()
    link = SubmissionLink.objects.create(submission=project, kind="repo", provider="github",
                                         url="https://github.com/example/integrity")
    rows = []
    deadline = SubmissionStage.objects.create(event=event, position=1, name="Closed stage",
                                              deadline=now - timedelta(minutes=5)) if stage else None
    enabled = settings.PII_ENCRYPTION_ENABLED
    settings.PII_ENCRYPTION_ENABLED = False
    try:
        for sequence in (1, 2):
            snapshot = SubmissionSnapshot.objects.create(submission=project, sequence=sequence,
                submitted_by=owner, project={"title": "Retained"}, content_sha256="a" * 64)
            SnapshotLink.objects.create(snapshot=snapshot, link=link, kind="repo", provider="github", url=link.url)
            if stage:
                SnapshotStage.objects.create(snapshot=snapshot, stage=deadline)
            rows.append(SubmissionIntegrityCheck.objects.create(event=event, makerspace=space, snapshot=snapshot,
                state="clear" if stage else "pending", next_attempt_at=now))
    finally:
        settings.PII_ENCRYPTION_ENABLED = enabled
    return now, rows


def provider_result(event):
    return [{"sha": "b" * 40, "commit": {"committer": {"date": (event.starts_at - timedelta(days=1)).isoformat()}}}]


def invoke(worker, space, rows, now):
    if worker == "stage":
        return stage_integrity.sweep_after_deadline(space, now)
    if worker == "early_sweep":
        return integrity_jobs.sweep_space(space, now)
    return integrity_jobs.run_check(rows[0], now)


def assert_recorded_once(space, rows, worker, now):
    for check in rows:
        check.refresh_from_db()
        assert (check.state, check.attempts, check.checked_at, check.after_deadline_state) == (
            ("clear", 0, None, "flagged") if worker == "stage" else ("flagged", 1, now, ""))
        flag = SubmissionIntegrityFlag.objects.get(snapshot=check.snapshot)
        assert (flag.rule_key, flag.evidence, flag.severity) == (
            "github_push_after_stage_deadline" if worker == "stage" else "github_commit_before_kickoff",
            {"commit_sha": "b" * 40}, "informational")
        assert AuditLog.objects.filter(makerspace=space, action="event.submission_integrity_flagged",
                                       target_id=str(flag.pk)).count() == 1
    assert SubmissionIntegrityFlag.objects.count() == len(rows)
    assert AuditLog.objects.filter(makerspace=space, action="event.submission_integrity_flagged").count() == len(rows)


@pytest.mark.parametrize("worker", ["early", "early_sweep", "stage"])
@pytest.mark.parametrize("key", ["events.hackathons", "events.submission_integrity"])
@pytest.mark.parametrize("outcome", ["evidence", "failure"])
def test_provider_disables_capability_before_return_without_preparation_or_writes(
        submission_world, monkeypatch, settings, worker, key, outcome):
    space, event, _, _, _, _, _ = submission_world
    now, rows = seed_checks(submission_world, worker == "stage", settings)
    features, calls, frozen = list(space.enabled_features), [], []
    before_checks = list(SubmissionIntegrityCheck.objects.order_by("pk").values())
    with ExitStack() as scope, monkeypatch.context() as blocked:
        def github(self, url, **kwargs):
            calls.append(url)
            assert len(calls) == 1  # The later stage check must never call the provider while off.
            space.enabled_features = [feature for feature in features if feature != key]
            space.save(update_fields=["enabled_features"])
            frozen.append(retained(space))
            scope.enter_context(no_writes())  # Only after the real switch mutation.
            preparation_calls = block_preparation(blocked)
            frozen.append(preparation_calls)
            if outcome == "failure":
                raise TimeoutError("ordinary provider failure")
            return provider_result(event)
        monkeypatch.setattr(GitHubHttp, "get_json", github)
        assert invoke(worker, space, rows, now) == (None if worker == "early" else 0)
        assert len(calls) == 1
        assert frozen[1] == []
        assert retained(space) == frozen[0]
        assert list(SubmissionIntegrityCheck.objects.order_by("pk").values()) == before_checks
        assert SubmissionIntegrityFlag.objects.count() == 0
        assert AuditLog.objects.filter(action="event.submission_integrity_flagged").count() == 0
        no_custody(space)
    space.enabled_features = features
    space.save(update_fields=["enabled_features"])
    restored_calls = []
    def restored(self, url, **kwargs):
        restored_calls.append(url)
        return provider_result(event)
    monkeypatch.setattr(GitHubHttp, "get_json", restored)
    assert invoke(worker, space, rows, now) == ("flagged" if worker == "early" else 2)
    recorded = rows[:1] if worker == "early" else rows
    assert_recorded_once(space, recorded, worker, now)
    before = retained(space)
    with no_writes():
        assert invoke(worker, space, rows, now) == ("flagged" if worker == "early" else 0)
    assert len(restored_calls) == len(recorded)
    assert retained(space) == before
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 1
    no_custody(space)


@pytest.mark.parametrize("worker", ["early", "stage"])
@pytest.mark.parametrize("key", ["events.hackathons", "events.submission_integrity"])
def test_integrity_switch_is_rechecked_under_canonical_persistence_locks(
        submission_world, monkeypatch, settings, worker, key):
    space, event, _, _, _, _, _ = submission_world
    now, rows = seed_checks(submission_world, worker == "stage", settings)
    features, frozen = list(space.enabled_features), []
    monkeypatch.setattr(GitHubHttp, "get_json", lambda self, *args, **kwargs: provider_result(event))
    original = services_write_boundary.write_boundary

    @contextmanager
    def switched_before_locks(target, **kwargs):
        # The post-provider gate has passed, but acquisition has not started.
        space.enabled_features = [feature for feature in features if feature != key]
        space.save(update_fields=["enabled_features"])
        frozen.append(retained(space))
        with no_writes(), original(target, **kwargs):
            try:
                yield
            finally:
                assert retained(space) == frozen[0]

    monkeypatch.setattr(services_write_boundary, "write_boundary", switched_before_locks)
    with pytest.raises(SurfaceOff) as caught:
        invoke(worker, space, rows, now)
    assert (caught.value.status_code, str(caught.value.detail["code"]),
            str(caught.value.detail["feature"])) == (404, "feature_disabled", key)
    assert len(frozen) == 1
    assert retained(space) == frozen[0]
    assert SubmissionIntegrityFlag.objects.count() == 0
    for check in rows:
        check.refresh_from_db()
        assert (check.state, check.attempts, check.checked_at, check.after_deadline_state) == (
            "clear" if worker == "stage" else "pending", 0, None, "")
    monkeypatch.setattr(services_write_boundary, "write_boundary", original)
    space.enabled_features = features
    space.save(update_fields=["enabled_features"])
    assert invoke(worker, space, rows, now) == (2 if worker == "stage" else "flagged")
    assert_recorded_once(space, rows if worker == "stage" else rows[:1], worker, now)
