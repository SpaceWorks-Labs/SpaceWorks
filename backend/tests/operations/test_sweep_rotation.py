"""Bounded sweeps take turns, so rows that stay due never starve the rows behind them (servability L1)."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest import mock
from uuid import UUID

import pytest
from django.core.cache import cache

from apps.makerspaces.models import Makerspace
from apps.operations.cloud_jobs import bounded, rotation
from tests.closed_space_helpers import sweep_queries


class Rows:
    """The few queryset calls `rotation` makes, over plain numbers."""

    def __init__(self, values):
        self.values = sorted(values)

    def order_by(self, field):
        assert field == "pk"
        return self

    def filter(self, **rule):
        (name, bound), = rule.items()
        keep = {"pk__gt": lambda v: v > bound, "pk__lte": lambda v: v <= bound, "pk__in": lambda v: v in bound}[name]
        return Rows([value for value in self.values if keep(value)])

    def values_list(self, field, flat):
        return self.values


@pytest.fixture(autouse=True)
def fresh_cache():
    cache.clear()
    yield
    cache.clear()


def test_stuck_rows_do_not_hold_back_the_rows_behind_them():
    stuck, waiting = {1, 2, 3}, {4, 5}
    for _ in range(3):
        waiting -= set(rotation.take(Rows(stuck | waiting), "t", 2))
    assert waiting == set()


def test_every_run_fills_its_batch_and_comes_round_to_the_start():
    rows = Rows([1, 2, 3])
    assert [rotation.take(rows, "t", 2) for _ in range(3)] == [[1, 2], [3, 1], [2, 3]]


def test_a_batch_that_holds_every_row_returns_every_row_each_time():
    assert [sorted(rotation.take(Rows([1, 2]), "t", 10)) for _ in range(3)] == [[1, 2]] * 3


def test_sweeps_keep_separate_places_and_a_lost_place_starts_again():
    rows = Rows([1, 2, 3])
    assert rotation.take(rows, "a", 1) == rotation.take(rows, "b", 1) == [1]
    assert rotation.take(rows, "a", 1) == [2]
    cache.clear()
    assert rotation.take(rows, "a", 1) == [1]


def test_nothing_due_keeps_the_place():
    rotation.take(Rows([1, 2]), "t", 1)
    assert rotation.take(Rows([]), "t", 1) == []
    assert rotation.take(Rows([1, 2]), "t", 1) == [2]


def test_groups_take_turns_to_go_first():
    assert [rotation.shift("t", 2) for _ in range(4)] == [0, 1, 0, 1]
    assert rotation.shift("one", 1) == rotation.shift("none", 0) == 0


def events_expiry():
    from apps.events import reminders_payments
    reminders_payments.due_expiries(5)


def events_reminder():
    from apps.events import reminders_payments
    reminders_payments.due_reminders(5)


def pay_window():
    from apps.events import pay_window as module
    module.due(5)


def broadcasts():
    from apps.events.programme.broadcast_schedule import resume_scheduled_broadcasts
    resume_scheduled_broadcasts.run()


def certificate_batches():
    from apps.events.tasks_cloud import resume_certificates_task
    resume_certificates_task.run()


def pledges():
    from django.utils import timezone
    from apps.payments.donations.pledges import due_pledge_ids
    due_pledge_ids(5, timezone.localdate())


def perks():
    from django.utils import timezone
    from apps.payments.donations.tasks import due_perk_ids
    due_perk_ids(5, timezone.localdate())


def job_flow():
    from apps.machines.job_sweeps import run_job_flow_sweep
    run_job_flow_sweep()


def sessions():
    from apps.machines import sessions_sweep
    list(sessions_sweep._rows())


def supervised():
    from apps.machines import supervised_close
    list(supervised_close.open_rows(5))


def admissions():
    from apps.makerspaces.membership_admission_payments import sweep_admissions
    sweep_admissions(limit=5)


def join_order():
    from apps.makerspaces.membership_join_hold import sweep_join_order
    sweep_join_order(limit=5)


def missing_bills():
    from apps.payments.bill_sweeper import issue_missing_bills
    issue_missing_bills(limit=5)


def releases():
    from apps.payments.refund_case_sweeper import _release_cancelled_charges
    _release_cancelled_charges(Makerspace(pk=1), limit=5, counts={}, events_live=True, bookings_live=True)


def subject_exports():
    from apps.data_export.subject_tasks import sweep_subject_exports_task
    sweep_subject_exports_task.run()


def artifacts():
    from apps.backup.reconciliation import _reconcile_artifact_uploads
    _reconcile_artifact_uploads(5)


def expired_archives():
    from apps.backup.services_access import purge_expired_archives
    purge_expired_archives(limit=5)


def photo_batches():
    from apps.card_designs.photo_batch_apply import expire_stalled
    expire_stalled(limit=5)


def key_jobs():
    from apps.encryption.rekey_tasks import advance_running
    advance_running()


def escalations():
    from apps.integrations.operation_failure_policy import sweep
    sweep(limit=5)


def media_grants():
    from apps.integrations.notification_media import cleanup_grants
    cleanup_grants(5)


def import_payloads():
    from apps.admin_api.tasks import purge_expired_import_payloads
    purge_expired_import_payloads.run()


def trials():
    from apps.managed_hosting.trials import sweep
    sweep()


def announcements():
    from apps.space_controls.announcements import send_due_emails
    send_due_emails()


def card_jobs():
    """Stuck cut-outs, designs to issue for an event, and the bulk card jobs."""
    from apps.card_designs.tasks import resume_card_jobs
    resume_card_jobs.run()


def card_results():
    """Stalled and expired photo batches, and the files of finished card jobs."""
    from apps.card_designs.tasks import purge_expired_card_job_results
    purge_expired_card_job_results.run()


def contributor_notices():
    from apps.events.tasks_contributions import maintain_tenant
    maintain_tenant(Makerspace(pk=1), {"processed": 0, "failed": 0, "skipped": 0})


def follow_ups():
    from django.utils import timezone
    from apps.events import join_followup
    with mock.patch.object(join_followup, "policy_for", lambda space: SimpleNamespace(join_followup_delay_hours=1)):
        join_followup._send_for_space(Makerspace(pk=1), timezone.now())


def loan_charges():
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges
    sweep_missing_loan_charges(limit=5)


def session_charges():
    from django.utils import timezone
    from apps.machines import sessions_sweep
    list(sessions_sweep._failed_charges(timezone.now()))


def report_exports():
    from django.utils import timezone
    from apps.operations.report_export_jobs import sweep_export_jobs
    sweep_export_jobs(timezone.now())


@pytest.mark.parametrize("sweep,passes", [
    (events_expiry, 1), (events_reminder, 1), (pay_window, 1), (broadcasts, 1), (certificate_batches, 2),
    (pledges, 1), (perks, 1), (job_flow, 5), (sessions, 1), (supervised, 1), (admissions, 8), (join_order, 2),
    (missing_bills, 1), (releases, 2), (subject_exports, 2), (artifacts, 2), (expired_archives, 1),
    (photo_batches, 1), (key_jobs, 1), (escalations, 1), (media_grants, 1),
    (import_payloads, 1), (trials, 1), (announcements, 2),
    (card_jobs, 3), (card_results, 3), (contributor_notices, 2), (follow_ups, 1),
    (loan_charges, 3), (session_charges, 1), (report_exports, 3),
], ids=lambda value: getattr(value, "__name__", ""))
def test_each_sweep_continues_after_the_last_run(monkeypatch, sweep, passes):
    """The due list starts behind the row where the previous run stopped."""
    uuid_keys = sweep in (artifacts, expired_archives, subject_exports, report_exports)
    last = UUID(int=41) if uuid_keys else 41
    taken = []
    real = rotation.take

    def take(rows, label, limit, **options):
        cache.set(rotation._key(label), last, timeout=None)
        taken.append(label)
        return real(rows, label, limit, **options)

    monkeypatch.setattr(rotation, "take", take)
    monkeypatch.setattr("apps.managed_hosting.hosting_type.hosting_active", lambda: True)
    if sweep is missing_bills:
        monkeypatch.setattr("apps.payments.bill_sweeper.feature_enabled", lambda *args: True)
        monkeypatch.setattr("apps.payments.bill_sweeper.fanout_tenant_write", lambda *a, **k: nullcontext(True))
        monkeypatch.setattr(bounded, "page", lambda *args, **kwargs: [Makerspace(pk=1)])

    queries = sweep_queries(monkeypatch, sweep)

    assert len(taken) == len(set(taken)) == passes
    after = last.hex if uuid_keys else f"> {last}"
    assert sum(" > " in sql and str(after) in sql.replace("-", "") for sql in queries) >= passes


@pytest.mark.parametrize("raising", [False, True])
def test_event_designs_that_stay_due_do_not_keep_card_jobs_out_of_a_free_chunk(monkeypatch, raising):
    """R31 N3: 25 designs of a frozen space filled every chunk of 25, so no card job was ever worked on."""
    from apps.card_designs import cutouts, job_runner, staff_card_hooks, tasks

    done = []

    @contextmanager
    def frozen(space_id, **_values):
        done.append(space_id)
        yield False

    def run_chunk(job_id):
        done.append(f"job {job_id}")
        if raising:
            raise RuntimeError("no answer")

    monkeypatch.setattr(cutouts, "resume_stuck", lambda **_k: 0)
    monkeypatch.setattr(staff_card_hooks, "retry_staff_card_revocations", lambda **_k: None)
    monkeypatch.setattr(job_runner, "run_chunk", run_chunk)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", frozen)
    monkeypatch.setattr(rotation, "take", lambda _rows, _label, limit, **_more: [7][:limit])
    monkeypatch.setattr(rotation, "batch", lambda _rows, _label, limit: SimpleNamespace(
        values_list=lambda *_fields: [(pk, 5) for pk in range(1, 26)][:limit]))
    with bounded.scope(SimpleNamespace(limit=25, checkpoint={}, check=lambda: None)) as progress:
        try:
            tasks.resume_card_jobs.run()
        except bounded._StopChunk:
            pass
    assert done == ["job 7"] + [5] * 24 and progress.processed == 25
