"""Live reconciliation command census crossed with every stored Payment state."""
from functools import lru_cache

import pytest
from django.urls import get_resolver, reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.payments import views_reconciliation as views
from apps.payments.models import ManualSettlement, Payment
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import _methods, _walk
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_isolation import rolled_back
from tests.payments.ledger_fixtures_cx11b_g5 import receipt, seed
from tests.payments.route_support_cx11b_g5 import no_domain_writes, personal_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
STATE_CASES = {"pending": "change", "paid_online": "terminal", "paid_offline": "terminal",
               "waived": "terminal", "canceled": "terminal"}


@lru_cache(maxsize=1)
def operations():
    rows = set()
    for _template, entry in _walk(get_resolver().url_patterns):
        cls = getattr(entry.callback, "cls", None)
        if cls is not None and issubclass(cls, (views._PaymentActionView, views._PaymentBulkActionView)):
            assert _methods(entry.callback) == {"POST"}
            rows.add((entry.name, cls.target_status, issubclass(cls, views._PaymentBulkActionView)))
    return tuple(sorted(rows))


def test_every_live_reconciliation_command_and_payment_state_has_a_case():
    assert set(STATE_CASES) == set(Payment.Status.values)
    assert len(operations()) == 4, "Review new single/bulk command semantics before extending this census"
    assert {target for _name, target, _bulk in operations()} == {"paid_offline", "waived"}
    assert {bulk for _name, _target, bulk in operations()} == {False, True}


def request(s, operation, caller=None):
    name, target, bulk = operation
    kwargs = {"makerspace_id": s.space.pk}
    body = {"ids": [s.payment.pk]} if bulk else {}
    if not bulk:
        kwargs["payment_id"] = s.payment.pk
    if target == "paid_offline":
        body["settlement"] = {**receipt("CX9-CENSUS"), "received_at": receipt()["received_at"].isoformat()}
    return (caller or s.client).post(reverse(name, kwargs=kwargs), body, format="json")


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (Payment, ManualSettlement, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", operations(), ids=lambda operation: operation[0])
@pytest.mark.parametrize("status", Payment.Status.values)
def test_every_command_state_exact_transition_or_terminal_refusal(native, operation, status):
    s = seed(native)
    Payment.objects.filter(pk=s.payment.pk).update(status=status)
    before = snapshot()
    if STATE_CASES[status] == "terminal":
        with no_domain_writes():
            response = request(s, operation)
        assert (response.status_code, response.json()["code"], response.json()["payment_ids"]) == (
            409, "payment_terminal", [s.payment.pk],
        )
        assert snapshot() == before
        return
    response = request(s, operation)
    assert response.status_code == 200
    _name, target, bulk = operation
    result = response.data[0] if bulk else response.data
    assert (result["id"], result["status"]) == (s.payment.pk, target)
    payment = Payment.objects.get(pk=s.payment.pk)
    assert (payment.status, payment.amount, payment.currency, payment.provider) == (
        target, s.payment.amount, "inr", "unclaimed",
    )
    if target == "paid_offline":
        saved = ManualSettlement.objects.get(payment=payment)
        assert (saved.method, saved.reference, saved.amount, saved.currency, saved.recorded_by_id) == (
            "cash", "CX9-CENSUS", payment.amount, payment.currency, s.actor.pk,
        )
    else:
        assert ManualSettlement.objects.filter(payment=payment).count() == 0
    action = "payment.paid_offline" if target == "paid_offline" else "payment.waived"
    assert list(AuditLog.objects.filter(makerspace=s.space).values_list("action", flat=True)) == [action]
    committed = snapshot()
    with no_domain_writes():
        replay = request(s, operation)
    assert (replay.status_code, replay.json()["code"], replay.json()["payment_ids"]) == (
        409, "payment_terminal", [payment.pk],
    )
    assert snapshot() == committed


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", operations(), ids=lambda operation: operation[0])
def test_each_command_checks_every_catalogue_role_before_changing_membership_money(native, operation):
    s = seed(native)
    for role in ROLE_CATALOG:
        actor = staff_account(s.space, "cx9-reconcile-" + role.slug, role.slug)
        caller = personal_client(actor, s.space, native) if role.slug == "member" else client_for(actor, s.space, native)
        before = snapshot()
        allowed = bool(role.granted_actions & {rbac.Action.RECORD_PAYMENT, rbac.Action.MANAGE_MAKERSPACE})
        if allowed:
            with rolled_back():
                response = request(s, operation, caller)
                assert response.status_code == 200
                assert Payment.objects.get(pk=s.payment.pk).status == operation[1]
                assert AuditLog.objects.filter(actor=actor, action="payment." + operation[1]).count() == 1
        else:
            with no_domain_writes():
                response = request(s, operation, caller)
            assert (response.status_code, response.json()["code"]) == (403, "permission_denied")
        assert snapshot() == before
