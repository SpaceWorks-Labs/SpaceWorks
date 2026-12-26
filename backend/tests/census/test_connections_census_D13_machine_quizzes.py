"""The machine quiz switches govern options, writes and member projections."""
import pytest
from apps.forms_quiz.models import Quiz, QuizAttempt
from apps.machines.access_grants import passing_quiz_ids
from apps.machines.views_member_machine_access import _required_tests
from django.urls import reverse
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.shadow_census_D13 import shadow_cycle
from tests.census.switches_census_D13 import world

from apps.audit.models import AuditLog
from apps.machines.models import Machine, MachineType
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_machines]
UPSTREAMS = ("membership", "feature:membership.quizzes")
ADMIN = "apps/admin_api/views_machine_quiz.py"
GRANTS = "apps/machines/access_grants.py"
MEMBER = "apps/machines/views_member_machine_access.py"


@pytest.mark.parametrize("upstream", UPSTREAMS)
def test_quiz_readers_apply_each_switch_without_changing_a_machine_or_attempt(upstream):
    space = world("d13-machine-quiz", {"machines", "membership"}, features={"membership.quizzes"})
    quiz = Quiz.objects.create(makerspace=space, title="Machine readiness", schema={})
    kind = MachineType.objects.create(makerspace=space, slug="d13-quiz", name="Laser")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser",
                                     required_quiz=quiz, is_public=True)
    other = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser without a test")
    member = community_member(space, "d13-machine-quiz-owner")
    attempt = QuizAttempt.objects.create(makerspace=space, quiz=quiz, membership=member,
                                         number=1, quiz_revision=1, status=QuizAttempt.Status.PASSED)
    client = space._d13_settings_client
    route = "admin-machine-required-quiz"
    configured, unconfigured = (reverse(route, args=[row.pk]) for row in (machine, other))
    quiz_item = {"id": quiz.pk, "title": quiz.title}
    off_code = "module_disabled" if upstream == "membership" else "feature_disabled"

    def call():
        # Send an assignment and a clear independently. A disabled assignment
        # stops at the first guard. Clearing an unset machine reaches the final
        # projection and keeps the machine row and its audit history unchanged.
        with no_domain_writes(route_name=route):
            choices = client.get(configured)
            assign = client.patch(configured, {"quiz_id": quiz.pk}, format="json")
            clear = client.patch(unconfigured, {"quiz_id": None}, format="json")
        space.refresh_from_db()
        tests = _required_tests(member.user, space, {machine.pk}, set())
        passes = list(passing_quiz_ids(member.user, space))
        return (answer(choices), choices.data, answer(assign),
                assign.data if assign.status_code == 200 else None,
                answer(clear), clear.data, tests, passes)

    def expected(enabled):
        setting = {"required_quiz": quiz_item, "quizzes_enabled": enabled}
        choices = {"count": int(enabled), "next": None, "previous": None,
                   "results": [quiz_item] if enabled else [], **setting}
        test = {"machine_id": machine.pk, "machine_name": machine.name,
                "quiz_title": quiz.title if enabled else None,
                "quiz_id": quiz.pk if enabled else None, "passed": enabled}
        return ((200, None), choices, (200, None) if enabled else (404, off_code),
                setting if enabled else None, (200, None),
                {"required_quiz": None, "quizzes_enabled": enabled}, [test],
                [{"quiz_id": quiz.pk}] if enabled else [])

    reader_cycle(
        space, upstream, call, expected_on=expected(True), expected_off=expected(False),
        readers={(ADMIN, "MachineQuizView.get"), (ADMIN, "MachineQuizView.patch"),
                 (GRANTS, "passing_quiz_ids"), (MEMBER, "_required_tests")},
        retained=(Machine.objects.filter(pk__in=[machine.pk, other.pk]),
                  QuizAttempt.objects.filter(pk=attempt.pk),
                  AuditLog.objects.filter(makerspace=space, action="machine.required_quiz_changed")),
    )


def test_machine_module_guards_quiz_settings_and_shadows_the_locked_write():
    space = world("d13-machine-quiz-module", {"machines"})
    kind = MachineType.objects.create(makerspace=space, slug="laser", name="Laser")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser")
    client = space._d13_settings_client
    route = "admin-machine-required-quiz"
    path = reverse(route, args=[machine.pk])
    projection = {"required_quiz": None, "quizzes_enabled": False}
    allowed = (200, None, projection)
    refused = (404, "module_disabled", "machines")

    def call(method):
        with no_domain_writes(route_name=route):
            response = client.get(path) if method == "get" else client.patch(path, {"quiz_id": None}, format="json")
        machine.refresh_from_db()
        assert machine.required_quiz_id is None
        assert not AuditLog.objects.filter(makerspace=space, action="machine.required_quiz_changed").exists()
        if response.status_code == 200 and method == "get":
            assert response.data == {"count": 0, "next": None, "previous": None, "results": [], **projection}
            return (*answer(response), {key: response.data[key] for key in projection})
        return (*answer(response), response.data if response.status_code == 200 else response.data["module"])

    reader_cycle(space, "machines", lambda: call("get"), expected_on=allowed, expected_off=refused,
                 readers={(ADMIN, "_machine")}, retained=(Machine.objects.filter(pk=machine.pk),))
    shadow_cycle(space, "machines", lambda _space, _key: call("patch"),
                 expected_on=allowed, expected_off=refused, readers={(ADMIN, "MachineQuizView.patch")})
