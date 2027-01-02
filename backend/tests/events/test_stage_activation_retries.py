"""B03 F1: a catch-up run retries failed people a bounded number of times and records who it skipped."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events.staged_forms import activation_runs, stage_workflow, transactions, trigger_service, work_models


@pytest.fixture
def run(monkeypatch):
    job = SimpleNamespace(pk=1, state="pending", actor=object(), cursor=0, version=1, failures=[],
                          participant_ids=[11, 22], effective_due_at=timezone.now() + timedelta(days=1),
                          pinned_form_revision_id=4, save=lambda: None,
                          stage_form=SimpleNamespace(state="published", published_revision_number=None,
                                                     current_revision=SimpleNamespace(pk=4)))
    rows = SimpleNamespace(select_for_update=lambda: rows, select_related=lambda *a: rows, get=lambda **k: job)
    monkeypatch.setattr(work_models, "StageActivationJob", SimpleNamespace(objects=rows))
    monkeypatch.setattr(transactions, "require_outer", lambda *a: None)
    monkeypatch.setattr(activation_runs.transaction, "atomic", nullcontext)
    monkeypatch.setattr(activation_runs.event_authority, "can", lambda *a, **_more: True)
    audits = []
    monkeypatch.setattr("apps.audit.services.record", lambda *a, **k: audits.append(k["meta"]))
    monkeypatch.setattr(trigger_service, "catchup_subject", lambda definition, *, event, owner_id: owner_id)
    given, broken = [], {22}

    def activate(*, subject, **kwargs):
        if subject in broken:
            raise RuntimeError("database hiccup")
        given.append(subject)

    monkeypatch.setattr(stage_workflow, "activate_locked", activate)
    locks = SimpleNamespace(account_ids=(11, 22))

    def step():
        stage_workflow.process_activation_locked(job_id=1, event=SimpleNamespace(makerspace=None), locks=locks, limit=10)

    return SimpleNamespace(job=job, step=step, given=given, broken=broken, audits=audits)


def test_a_failed_person_keeps_the_job_open_and_is_recorded(run):
    run.step()
    assert run.job.state == "pending" and run.job.cursor == 2
    assert run.job.failures == [{"participant_id": 22, "reason": "activation_failed", "attempts": 1, "retry": True}]
    assert run.audits[-1]["skipped_count"] == 1


def test_a_retry_gives_the_form_once_and_only_to_the_failed_person(run):
    run.step()
    run.broken.clear()
    run.step()
    assert run.given == [11, 22]
    assert run.job.state == "completed" and run.job.failures == []


def test_retries_are_bounded_and_end_as_partial(run):
    for _ in range(5):
        run.step()
    assert run.job.state == "partial" and run.given == [11]
    assert run.job.failures == [{"participant_id": 22, "reason": "activation_failed", "attempts": 3, "retry": False}]


def test_an_ineligible_person_is_recorded_and_not_retried(run, monkeypatch):
    monkeypatch.setattr(trigger_service, "catchup_subject",
                        lambda definition, *, event, owner_id: None if owner_id == 22 else owner_id)
    run.step()
    assert run.job.state == "partial"
    assert run.job.failures == [{"participant_id": 22, "reason": "not_eligible", "attempts": 1, "retry": False}]
