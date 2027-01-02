"""Only a manager with live reach may read or assign a machine's test."""
import pytest
from apps.forms_quiz.models import Quiz
from django.urls import reverse
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.modules.switch_matrix_helpers import live_space

from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineType
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_machines]
ROUTE = "admin-machine-required-quiz"
MACHINE_QUIZ_ROLE_CASES = {(ROUTE, "GET"), (ROUTE, "PATCH")}


@pytest.mark.parametrize("role", sorted(STORED))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_machine_test_roles_and_type_reach(role, transport):
    space = live_space("d07-machine-quiz", {"machines", "membership", "member_accounts"},
                       features={"membership.quizzes"})
    laser = MachineType.objects.create(makerspace=space, slug="d07-quiz-laser", name="Laser")
    mill = MachineType.objects.create(makerspace=space, slug="d07-quiz-mill", name="Mill")
    target = Machine.objects.create(makerspace=space, machine_type=laser, name="First machine")
    outside_type = Machine.objects.create(makerspace=space, machine_type=mill, name="Second machine")
    quiz = Quiz.objects.create(makerspace=space, title="Workshop entrance", schema={})
    if role == "member":
        actor = community_member(space, "machine-quiz-member").user
    else:
        actor = staff_account(space, "d07-machine-quiz-actor", role,
                              machine_types=(laser,) if role == "machine_manager" else ())
    client = clients_for(actor, space)[transport]
    source = reverse(ROUTE, args=[target.pk])
    body = {"quiz_id": quiz.pk}
    audits = AuditLog.objects.filter(makerspace=space, action="machine.required_quiz_changed")

    if role not in {"space_manager", "machine_manager"}:
        with no_domain_writes(route_name=ROUTE):
            for response in (client.get(source), client.patch(source, body, format="json")):
                assert answer(response) == (403, "permission_denied"), response.data
        target.refresh_from_db()
        assert target.required_quiz_id is None and not audits.exists()
        return

    item = {"id": quiz.pk, "title": quiz.title}
    read = client.get(source)
    assert answer(read) == (200, None)
    assert read.data == {"count": 1, "next": None, "previous": None, "results": [item],
                         "quizzes_enabled": True, "required_quiz": None}
    written = client.patch(source, body, format="json")
    assert answer(written) == (200, None)
    assert written.data == {"quizzes_enabled": True, "required_quiz": item}
    target.refresh_from_db()
    assert target.required_quiz_id == quiz.pk
    entry = audits.get()
    assert (entry.actor_id, entry.target_id, entry.meta) == (
        actor.pk, str(target.pk), {"from_quiz_id": None, "to_quiz_id": quiz.pk})

    if role == "machine_manager":
        outside = reverse(ROUTE, args=[outside_type.pk])
        foreign = live_space("d07-foreign-machine-quiz", {"machines"})
        foreign_kind = MachineType.objects.create(makerspace=foreign, slug="d07-foreign-laser", name="Foreign laser")
        foreign_machine = Machine.objects.create(makerspace=foreign, machine_type=foreign_kind, name="Foreign machine")
        foreign_url = reverse(ROUTE, args=[foreign_machine.pk])
        absent = reverse(ROUTE, args=[foreign_machine.pk + 1000])
        concealed = (403, "permission_denied") if transport == "native" else (404, "not_found")
        with no_domain_writes(route_name=ROUTE):
            for call in (client.get, lambda url: client.patch(url, body, format="json")):
                assert answer(call(outside)) == (404, "not_found")
                hidden, missing = call(foreign_url), call(absent)
                assert answer(hidden) == answer(missing) == concealed
                assert hidden.json() == missing.json()
        outside_type.refresh_from_db()
        assert outside_type.required_quiz_id is None and audits.count() == 1
