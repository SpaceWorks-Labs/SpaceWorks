"""Real stage commands retain owner custody; bare engines still fail closed."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.accounts.models import User
from apps.encryption.events_admission import EventsAdmissionRequired, require_grant, strict_scope
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.transactions import command
from apps.events.staged_forms.trigger_service import Participant
from .conftest import definition, participant
from .test_inline_submission import outer

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def refused(call):
    with pytest.raises(EventsAdmissionRequired) as caught:
        call()
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


def test_activation_needs_admission_even_with_real_locks_and_recovers_inside_the_boundary(stage_env):
    env = stage_env
    registration, application = participant(env)
    form = definition(env)
    with outer(env) as (event, locks):
        subject = Participant(event, env.owner.pk, registration, application)
        with strict_scope(event.pk, fresh=True):
            refused(lambda: activate_locked(definition=form, subject=subject, locks=locks))
        assert not form.assignments.exists()
        assignment = activate_locked(definition=form, subject=subject, locks=locks)
        assert (assignment.event_id, assignment.owner_member_id, assignment.state) == (event.pk, env.owner.pk, "open")
    assert form.assignments.count() == 1
    with strict_scope(env.event.pk, fresh=True):
        refused(lambda: assignment.response.answers_snapshot)


def test_stage_command_opens_its_owner_response_and_refuses_a_same_event_peer(stage_env):
    env = stage_env
    first_registration, first_application = participant(env)
    peer = User.objects.create_user(username="r44-peer-" + uuid4().hex, account_kind="member")
    other = SimpleNamespace(**{**vars(env), "owner": peer})
    second_registration, second_application = participant(other, email="peer@example.test")
    form = definition(env)
    with outer(env) as (event, locks):
        first = activate_locked(definition=form,
            subject=Participant(event, env.owner.pk, first_registration, first_application), locks=locks)
        second = activate_locked(definition=form,
            subject=Participant(event, peer.pk, second_registration, second_application), locks=locks)
    first_response, second_response = first.response, second.response
    with strict_scope(env.event.pk, fresh=True):
        with command(event_id=env.event.pk, actor=env.owner, data={"operation_id": uuid4()},
                action=f"stage_response.read:{first_response.pk}", owner=True) as ctx:
            require_grant(event_id=ctx.event.pk, account_id=env.owner.pk)
            assert first_response.answers_snapshot == "{}"
            refused(lambda: second_response.answers_snapshot)
        refused(lambda: first_response.answers_snapshot)
