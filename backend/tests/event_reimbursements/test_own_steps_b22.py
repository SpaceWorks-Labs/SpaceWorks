"""backend-B22-r2 F4 F5 (decision 2245): nobody acts as staff at any step of their own reimbursement. DB-free."""

import ast
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.utils import timezone

from apps.event_reimbursements import transactions as reimbursement_transactions
from apps.event_reimbursements import urls_admin
from apps.payments.event_payouts import authority, queries, urls_finance

from .own_steps import ASKING, BATCH_STEPS, NO_PERSON, P, R, STAFF_STEPS, UNROUTED

APPS = Path(settings.BASE_DIR) / "apps"


def _functions(package):
    for path in sorted((APPS / package).glob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef):
                yield (package, path.stem, node.name), node


def _calls(node, name):
    return [call for call in ast.walk(node) if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name) and call.func.id == name]


def _keyword(call, name):
    return next((item.value for item in call.keywords if item.arg == name), None)


def _staff_commands(package):
    """Functions that open the shared command boundary as staff, with that call."""
    for where, node in _functions(package):
        for call in _calls(node, "command"):
            owner = _keyword(call, "owner")
            if not (isinstance(owner, ast.Constant) and owner.value is True):
                yield where, call


def test_every_staff_route_that_writes_is_a_listed_step():
    writes = {route.name for route in (*urls_admin.urlpatterns, *urls_finance.urlpatterns)
              if any(hasattr(route.callback.view_class, method) for method in ("post", "put", "patch", "delete"))}
    assert writes == {*STAFF_STEPS, *BATCH_STEPS, *ASKING, *NO_PERSON}


def test_every_staff_command_is_a_listed_step():
    listed = {step for steps in (*STAFF_STEPS.values(), *NO_PERSON.values(), UNROUTED) for step in steps}
    found = {where for package in (R, P) for where, _call in _staff_commands(package)}
    assert found == listed | set(ASKING.values())


def test_every_step_about_a_person_names_them_so_the_boundary_can_refuse():
    nameless = {where for where, call in _staff_commands(R) if _keyword(call, "account_ids") is None}
    assert nameless == {step for steps in NO_PERSON.values() for step in steps}


@pytest.mark.parametrize(("package", "name"), [(R, "command"), (P, "command"), (P, "create")])
def test_the_boundaries_and_the_batch_call_the_shared_check(package, name):
    stem = "exports" if name == "create" else "transactions"
    node = next(node for where, node in _functions(package) if where == (package, stem, name))
    assert len(_calls(node, "refuse_own")) == 1


def test_only_asking_for_money_is_open_to_the_person_themselves():
    assert reimbursement_transactions.OWN_STAFF_ACTIONS == {"staff_claim.file"}


def test_a_colleague_sees_the_steps_and_the_payee_sees_none(monkeypatch):
    from apps.accounts import rbac
    from apps.payments.event_payouts import eligibility_workflow, payee_workflow

    payee = SimpleNamespace(state="current", verified_at=timezone.now(), purge_due_at=timezone.now() + timedelta(days=1))
    row = SimpleNamespace(pk=1, makerspace_id=1, owner_member_id=7, state="open", approved_minor=1000,
                          eligibility_status="eligible", hold_reason_code="", entries=SimpleNamespace(exists=lambda: True))
    monkeypatch.setattr(payee_workflow, "current", lambda _row, **_more: payee)
    monkeypatch.setattr(eligibility_workflow, "active_holds", lambda _row, **_more: SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr(rbac, "can", lambda *_args: True)
    for person, expected in ({4}, False), ({4, 7}, True):  # 7 is an account merged into 4
        monkeypatch.setattr(authority, "actor_ids_for", lambda _user, person=person: person)
        actions = queries.allowed_actions(row, request=SimpleNamespace(user=object()), effective_paid=0)
        assert (actions == ["read"]) is expected
