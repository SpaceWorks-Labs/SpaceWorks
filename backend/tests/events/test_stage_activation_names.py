"""B03 r2 F6: a run names whom it skipped to those who may see them, and one failure stops nobody else. PostgreSQL."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.events import unit_scope
from apps.events.staged_forms import stage_workflow
from apps.events.staged_forms.activation_runs import recent_runs
from apps.events.staged_forms.response_models import StageFormAssignment
from apps.events.staged_forms.tasks import reconcile_event
from apps.events.staged_forms.work_models import StageActivationJob
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.checkin_helpers import make_member

from .staged_forms.conftest import definition, participant, stage_env  # noqa: F401

pytestmark = pytest.mark.django_db


def test_one_failure_is_named_and_the_other_gets_the_form_once(stage_env, monkeypatch, settings):  # noqa: F811
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    env = stage_env
    broken, _ = participant(env)
    other = make_member(env.space, username="second")
    given, _ = participant(SimpleNamespace(**{**vars(env), "owner": other}), email="second@example.test")
    form = definition(env, published_at=env.now + timedelta(minutes=1))
    real = stage_workflow.activate_locked

    def activate(*, subject, **kwargs):
        if subject.owner_member_id == env.owner.pk:
            raise RuntimeError("database hiccup")
        return real(subject=subject, **kwargs)

    monkeypatch.setattr(stage_workflow, "activate_locked", activate)
    StageActivationJob.objects.create(event=env.event, stage_form=form, actor=env.manager, operation_id=uuid4(),
        command_digest="1" * 64, participant_ids=[broken.member_id, given.member_id],
        effective_due_at=env.now + timedelta(days=1), pinned_form_revision=form.current_revision)
    for _ in range(5):
        reconcile_event(env.event.pk)

    assert StageFormAssignment.objects.filter(stage_form=form, registration=given).count() == 1
    assert not StageFormAssignment.objects.filter(stage_form=form, registration=broken).exists()
    assert list(NotificationEnvelope.objects.filter(source_kind="event.stage_form").values_list(
        "event", "recipient_id")) == [("stage_form.opened", other.pk)]
    [run] = recent_runs(form, env.manager)
    assert run["state"] == "partial" and [row["participant_id"] for row in run["skipped"]] == [env.owner.pk]
    assert run["skipped"][0]["name"]
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *_: {other.pk})
    assert recent_runs(form, env.manager)[0]["skipped"][0]["name"] == ""
