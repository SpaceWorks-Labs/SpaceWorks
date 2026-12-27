"""unit-scope-wider-6 F1 to F3 (2296, 2343): the public print queue, open access and the required test serve every unit.

The cases marked `django_db` need PostgreSQL; the others do not.
"""
from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.admin_api import (views_machine_access as access_views, views_machine_public_queue as queue_views,
                            views_machine_quiz as quiz_views)
from apps.audit.models import AuditLog
from apps.forms_quiz.models import Quiz
from apps.machines import service_public_queue as queue_service, unit_access
from apps.machines.models import Machine, ServiceQueue
from tests.admin_api.unit_scope_3_support import A, ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units


def test_the_public_print_queue_is_switched_by_whole_space_staff_only(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(queue_views, "_space", lambda *_a: SPACE)
    monkeypatch.setattr(queue_views, "require_printer_queue_authority", lambda *_a: None)
    monkeypatch.setattr(queue_views, "enable_public_queue", lambda *_a, **_k: None)
    monkeypatch.setattr(queue_views, "public_queue_setting", lambda *_a: None)
    monkeypatch.setattr(queue_service, "assert_write_allowed", create_autospec(queue_service.assert_write_allowed, return_value=None))
    monkeypatch.setattr(queue_service, "require_module_locked", lambda *_a: SPACE)
    monkeypatch.setattr(queue_service, "require_printer_queue_authority", lambda *_a: None)
    view = queue_views.PublicPrinterQueueView()
    limits.narrow = {A.MANAGE_MACHINES}
    for body in ({"enabled": True}, {"enabled": False}, {"enabled": "broken"}):
        assert refused(view.post, NS(user=ACTOR, data=body), SPACE.pk)
    assert refused(queue_service.enable_public_queue.__wrapped__, SPACE, ACTOR)  # asked again under the lock
    assert view.get(NS(user=ACTOR), SPACE.pk).status_code == 200
    limits.narrow = set()
    assert view.post(NS(user=ACTOR, data={"enabled": True}), SPACE.pk).status_code == 200


def test_open_access_and_the_required_test_follow_the_unit_that_added_the_machine(monkeypatch):
    limited = timezone.now()
    state = NS(people={3: limited})
    monkeypatch.setattr(unit_access, "unit_people", lambda *_a: state.people)
    row = lambda who, at: Machine(pk=5, makerspace=SPACE, created_by_id=who, created_at=at)
    own, theirs, earlier = row(3, limited), row(9, limited), row(3, limited - timedelta(seconds=1))
    for machine in (theirs, earlier):
        for module, view in ((access_views, access_views.MachineOpenAccessView()),
                             (quiz_views, quiz_views.MachineQuizView())):
            monkeypatch.setattr(module, "resolve_machine", lambda *_a, found=machine: found)
            monkeypatch.setattr(module, "require_module", lambda *_a: None)
            monkeypatch.setattr(access_views.access, "is_machine_admin", lambda *_a: True)
            monkeypatch.setattr(quiz_views, "is_machine_admin", lambda *_a: True)
            assert refused(view.patch, NS(user=ACTOR, data={}), machine.pk)  # before the body is validated
        assert unit_access.of_other_units(state.people, machine)
    assert unit_access.require_member_access_authority(ACTOR, own) is None
    state.people = None  # whole-space staff
    assert unit_access.require_member_access_authority(ACTOR, theirs) is None


def test_the_check_is_asked_again_on_the_locked_machine(monkeypatch):
    machine = Machine(pk=5, makerspace=SPACE, created_by_id=9, created_at=timezone.now())
    answers = iter([None, {3: timezone.now()}] * 2)  # the limit lands between the first check and the lock
    monkeypatch.setattr(unit_access, "unit_people", lambda *_a: next(answers))
    locked = NS(objects=NS(select_for_update=lambda: NS(get=lambda **_k: machine)))
    monkeypatch.setattr(access_views.access, "is_machine_admin", lambda *_a: True)
    monkeypatch.setattr(quiz_views, "is_machine_admin", lambda *_a: True)
    monkeypatch.setattr(access_views, "lock_makerspaces", create_autospec(access_views.lock_makerspaces, return_value=None))
    monkeypatch.setattr(access_views, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(access_views, "refuse_if_retired", lambda *_a: None)
    monkeypatch.setattr(quiz_views, "tenant_write", lambda *_a: nullcontext())
    monkeypatch.setattr(quiz_views, "require_module_locked", lambda *_a: SPACE)
    for module in (access_views, quiz_views):
        monkeypatch.setattr(module, "resolve_machine", lambda *_a: machine)
        monkeypatch.setattr(module, "require_module", lambda *_a: None)
        monkeypatch.setattr(module, "Machine", locked)
    assert refused(access_views.MachineOpenAccessView().patch, NS(user=ACTOR, data={"open_to_all_members": True}), 5)
    assert refused(quiz_views.MachineQuizView().patch, NS(user=ACTOR, data={"quiz_id": None}), 5)
    assert not machine.open_to_all_members


@pytest.mark.django_db(transaction=True)
def test_the_routes_refuse_a_limited_manager_except_on_the_units_own_machine():
    case = adapter_case("wider6")
    space, boss, kind = case["space"], case["client"], case["machine"].machine_type
    space.enabled_modules = sorted({*space.enabled_modules, "membership"})
    space.enabled_features = sorted({*space.enabled_features, "membership.quizzes"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    user = staff_account(space, "wider6-lead")
    confine(space, user, units(space)[0])
    lead = authenticated_client(user)
    tests = [Quiz.objects.create(makerspace=space, title=title, schema={}) for title in ("First", "Second")]
    shared = Machine.objects.create(makerspace=space, machine_type=kind, name="Shared", created_by=case["manager"],
                                    required_quiz=tests[0])
    own = Machine.objects.create(makerspace=space, machine_type=kind, name="Own", created_by=user)
    queue = reverse("admin-machine-service-public-printer-queue", args=[space.pk])
    detail = lambda api, machine: api.get(reverse("admin-machine-detail", args=[machine.pk])).json()

    def write(api, machine):
        bodies = [("open-access", {"open_to_all_members": value}) for value in (True, False)]
        bodies += [("required-quiz", {"quiz_id": value}) for value in (tests[1].pk, None)]
        return [api.patch(reverse(f"admin-machine-{name}", args=[machine.pk]), body, format="json")
                for name, body in bodies]

    state = lambda: (list(Machine.objects.order_by("pk").values()), list(ServiceQueue.objects.order_by("pk").values()),
                     AuditLog.objects.filter(makerspace=space).count())
    before = state()
    answers = write(lead, shared)
    answers += [lead.post(queue, {"enabled": value}, format="json") for value in (True, False, "x")]
    assert [refused_response(answer) for answer in answers] == [True] * 7
    assert state() == before
    assert (lead.get(queue).status_code, detail(lead, shared)["access_whole_space_only"]) == (200, True)
    assert [answer.status_code for answer in write(lead, own)] == [200] * 4
    assert not detail(lead, own)["access_whole_space_only"] and not detail(boss, shared)["access_whole_space_only"]
    assert [answer.status_code for answer in write(boss, shared)] == [200] * 4
    assert boss.post(queue, {"enabled": True}, format="json").status_code == 200
