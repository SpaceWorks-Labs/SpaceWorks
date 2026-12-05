"""Collection-sheet admission, row isolation and the shared monthly quota."""
from threading import Barrier, local
from datetime import timedelta

import pytest
from django.db import IntegrityError, connection
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import extra_used
from apps.payments.collection_sheet import MAX_ROWS, record_sheet
from apps.payments.models import ManualSettlement, Payment
from apps.payments.serializers_collection_sheet import CollectionRowSerializer
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.payments.money_subject_cx11b_p2 import subject
from tests.payments.route_support_cx11b_g5 import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
KEY = "collection_sheet_rows_monthly"


def setup(native=False, limit=None):
    s = seed(native)
    s.space.enabled_features += ["billing.collection_sheet"]
    s.space.resource_limit_overrides = {KEY: limit}
    s.space.save(update_fields=["enabled_features", "resource_limit_overrides"])
    s.url = reverse("billing-collection-sheet", kwargs={"makerspace_id": s.space.pk})
    return s


def row(payment, reference="CX9 سجل 💳"):
    return {"payment_id": payment.pk, "method": "cash", "reference": reference}


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (Payment, ManualSettlement, AuditLog))


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("count", [0, 1, MAX_ROWS, MAX_ROWS + 1])
def test_every_sheet_size_boundary_has_exact_rows_receipts_and_usage(native, count):
    s = setup(native)
    before = snapshot()
    response = s.client.post(s.url, {"rows": [row(s.payment)] * count}, format="json")
    if count == 0 or count > MAX_ROWS:
        assert response.status_code == 400
        assert response.data["rows"]["non_field_errors"][0].code == ("empty" if count == 0 else "max_length")
        assert snapshot() == before
        return
    assert response.status_code == 200
    assert response.json()["summary"] == {
        "rows": count, "recorded": 1, "awaiting_confirmation": 0, "failed": count - 1,
    }
    results = response.json()["results"]
    assert [(r["index"], r["payment_id"], r["outcome"], r["code"]) for r in results] == [
        (0, s.payment.pk, "recorded", ""),
        *((i, s.payment.pk, "failed", "duplicate_in_sheet") for i in range(1, count)),
    ]
    assert ManualSettlement.objects.get(payment=s.payment).reference == "CX9 سجل 💳"
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"
    assert extra_used(s.space, KEY) == count
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.paid_offline").count() == 1
    assert AuditLog.objects.get(makerspace=s.space, action="payment.collection_sheet_recorded").meta == {
        "rows": count, "recorded": 1, "awaiting_confirmation": 0, "failed": count - 1,
    }


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("limit", [0, 1])
def test_quota_zero_and_max_refuse_before_any_row_or_audit(native, limit):
    s = setup(native, limit)
    if limit:
        accepted = s.client.post(s.url, {"rows": [row(s.payment)]}, format="json")
        assert accepted.status_code == 200
        assert accepted.json()["summary"] == {"rows": 1, "recorded": 1, "awaiting_confirmation": 0, "failed": 0}
    before = snapshot()
    with no_domain_writes():
        response = s.client.post(s.url, {"rows": [row(s.payment)]}, format="json")
    assert (response.status_code, response.json()["code"], response.json()["limit"]) == (
        409, KEY + "_quota_reached", str(limit),
    )
    assert extra_used(s.space, KEY) == limit
    assert snapshot() == before


def test_replay_preserves_one_receipt_and_accounts_for_each_submitted_sheet():
    s = setup()
    for outcome, code in [("recorded", ""), ("failed", "payment_terminal")]:
        response = s.client.post(s.url, {"rows": [row(s.payment)]}, format="json")
        assert response.status_code == 200
        assert [(r["outcome"], r["code"]) for r in response.json()["results"]] == [(outcome, code)]
    assert ManualSettlement.objects.filter(payment=s.payment).count() == 1
    assert extra_used(s.space, KEY) == 2
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.paid_offline").count() == 1
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.collection_sheet_recorded").count() == 2


def test_foreign_payment_failure_does_not_prevent_the_scoped_row_settling():
    s = setup()
    # The existing foreign tenant has no caller standing. Its debt remains intact.
    from tests.return_helpers import make_space
    foreign = make_space("cx9-sheet-foreign")
    kind, target, person = subject(foreign, "membership")
    debt = Payment.objects.create(makerspace=foreign, subject_type=kind, subject_id=target.pk,
        member=person, amount="1", currency="inr", created_by=person, provider="unclaimed")
    response = s.client.post(s.url, {"rows": [row(debt), row(s.payment)]}, format="json")
    assert response.status_code == 200
    assert response.json()["summary"] == {"rows": 2, "recorded": 1, "awaiting_confirmation": 0, "failed": 1}
    assert [(r["payment_id"], r["outcome"], r["code"]) for r in response.json()["results"]] == [
        (debt.pk, "failed", "not_found"), (s.payment.pk, "recorded", ""),
    ]
    assert Payment.objects.get(pk=debt.pk).status == "pending"
    assert ManualSettlement.objects.filter(payment=debt).count() == 0
    assert AuditLog.objects.filter(makerspace=foreign).count() == 0
    assert extra_used(s.space, KEY) == 2


@pytest.mark.parametrize("method", ManualSettlement.Method.values)
def test_every_registered_receipt_method_keeps_the_exact_debt_and_reference(method):
    s = setup(limit=1)
    maximum = CollectionRowSerializer().fields["reference"].max_length
    response = s.client.post(s.url, {"rows": [{**row(s.payment, "س" * maximum), "method": method}]}, format="json")
    assert response.status_code == 200
    assert response.json()["summary"] == {"rows": 1, "recorded": 1, "awaiting_confirmation": 0, "failed": 0}
    saved = ManualSettlement.objects.get(payment=s.payment)
    assert (saved.method, saved.reference, saved.amount, saved.currency) == (method, "س" * maximum, s.payment.amount, "inr")
    assert extra_used(s.space, KEY) == 1


def test_receipt_reference_overflow_is_refused_before_using_a_sheet_row():
    s = setup(limit=1)
    maximum = CollectionRowSerializer().fields["reference"].max_length
    before = snapshot()
    with no_domain_writes():
        response = s.client.post(s.url, {"rows": [row(s.payment, "س" * (maximum + 1))]}, format="json")
    assert response.status_code == 400
    assert response.data["rows"][0]["reference"][0].code == "max_length"
    assert extra_used(s.space, KEY) == 0
    assert snapshot() == before


def test_monthly_usage_includes_the_exact_boundary_and_excludes_foreign_tenant(monkeypatch):
    from apps.audit.services import record
    from tests.return_helpers import make_space
    s = setup()
    entry = record(s.actor, "payment.collection_sheet_recorded", makerspace=s.space,
        target=s.space, meta={"rows": 7, "recorded": 0, "awaiting_confirmation": 0, "failed": 7})
    foreign = make_space("cx9-sheet-counter-foreign")
    record(s.actor, "payment.collection_sheet_recorded", makerspace=foreign,
        target=foreign, meta={"rows": 99})
    monkeypatch.setattr("apps.managed_hosting.extra_quota_counters.month_start", lambda: entry.created_at)
    assert extra_used(s.space, KEY) == 7
    monkeypatch.setattr("apps.managed_hosting.extra_quota_counters.month_start",
        lambda: entry.created_at + timedelta(microseconds=1))
    assert extra_used(s.space, KEY) == 0


@pytest.mark.parametrize("key", ["payments", "charges.enabled", "charges.membership", "membership", "email"])
def test_sheet_settles_existing_debt_with_each_creation_or_delivery_switch_off(key):
    s = setup(limit=1)
    from tests.payments.switch_helpers_cx11b_p2 import switch
    switch(s.space, key)
    response = s.client.post(s.url, {"rows": [row(s.payment)]}, format="json")
    assert response.status_code == 200
    assert response.json()["summary"] == {"rows": 1, "recorded": 1, "awaiting_confirmation": 0, "failed": 0}
    receipt = ManualSettlement.objects.get(payment=s.payment)
    assert (receipt.amount, receipt.currency, receipt.method) == (s.payment.amount, "inr", "cash")
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.collection_sheet_recorded").count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_sheet_creators_cannot_spend_the_same_last_monthly_row(monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL independent connections")
    s = setup(limit=1)
    kind, target, person = subject(s.space, "membership")
    other = Payment.objects.create(makerspace=s.space, subject_type=kind, subject_id=target.pk,
        member=person, amount="1", currency="inr", created_by=s.actor, provider="unclaimed")
    # Schedule both real usage reads before either sheet can settle. This is the
    # vulnerable preflight window, not a mock of the quota answer or reconciliation.
    from apps.managed_hosting import extra_quotas
    original, ready, schedule = extra_quotas.extra_used, Barrier(2), local()

    def observe_lock(execute, sql, params, many, context):
        upper = sql.upper()
        if ("MAKERSPACES_MAKERSPACE" in upper and "FOR UPDATE" in upper
                or "PG_ADVISORY_XACT_LOCK(" in upper):
            schedule.serialized = True
        return execute(sql, params, many, context)

    def counted(space, key):
        value = original(space, key)
        # A fixed implementation locks admission BEFORE counting. Do not put a
        # two-party barrier behind that lock: the second caller must wait for it.
        if key == KEY and not schedule.serialized:
            ready.wait(timeout=15)
        return value

    def create(index):
        schedule.serialized = False
        with connection.execute_wrapper(observe_lock):
            return record_sheet(actor=s.actor, space=s.space, rows=[row([s.payment, other][index])])

    with monkeypatch.context() as patch:
        patch.setattr(extra_quotas, "extra_used", counted)
        result = race_creators(create)
    assert result == [(201, "created"), (409, KEY + "_quota_reached")]
    assert extra_used(s.space, KEY) == 1
    assert ManualSettlement.objects.filter(payment__makerspace=s.space).count() == 1
    assert Payment.objects.filter(makerspace=s.space, status="paid_offline").count() == 1
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.collection_sheet_recorded").count() == 1


def test_sheet_usage_audit_failure_rolls_back_receipts_and_keeps_the_slot_available(monkeypatch):
    from apps.payments import collection_sheet
    from apps.payments.models import PaymentDocument

    s = setup(limit=1)
    s.space.enabled_features += ["billing.documents"]
    s.space.save(update_fields=["enabled_features"])
    before = snapshot()
    documents = list(PaymentDocument.objects.order_by("pk").values())
    original = collection_sheet.audit.record

    def fail_sheet_audit(actor, action, **kwargs):
        if action == "payment.collection_sheet_recorded":
            raise IntegrityError("CX9 sheet usage audit failed")
        return original(actor, action, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(collection_sheet.audit, "record", fail_sheet_audit)
        with pytest.raises(IntegrityError, match="^CX9 sheet usage audit failed$"):
            record_sheet(actor=s.actor, space=s.space, rows=[row(s.payment)])
    assert snapshot() == before
    assert list(PaymentDocument.objects.order_by("pk").values()) == documents
    assert extra_used(s.space, KEY) == 0
    result = record_sheet(actor=s.actor, space=s.space, rows=[row(s.payment)])
    assert result["summary"] == {"rows": 1, "recorded": 1, "awaiting_confirmation": 0, "failed": 0}
    assert ManualSettlement.objects.filter(payment=s.payment).count() == 1
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"
    assert PaymentDocument.objects.filter(payment=s.payment, kind="receipt").count() == 1
    assert extra_used(s.space, KEY) == 1
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.collection_sheet_recorded").count() == 1


def test_row_database_failure_uses_a_savepoint_and_the_next_row_still_settles(monkeypatch):
    from apps.payments import reconciliation

    s = setup(limit=2)
    kind, target, person = subject(s.space, "membership")
    other = Payment.objects.create(makerspace=s.space, subject_type=kind, subject_id=target.pk,
        member=person, amount="1", currency="inr", created_by=s.actor, provider="unclaimed")
    original = reconciliation._record_settlement

    def fail_first_receipt(payment, actor, settlement):
        receipt = original(payment, actor, settlement)
        if payment.pk == s.payment.pk:
            raise IntegrityError("CX9 row receipt failed")
        return receipt

    monkeypatch.setattr(reconciliation, "_record_settlement", fail_first_receipt)
    result = record_sheet(actor=s.actor, space=s.space, rows=[row(s.payment), row(other)])
    assert result["summary"] == {"rows": 2, "recorded": 1, "awaiting_confirmation": 0, "failed": 1}
    assert [(r["payment_id"], r["outcome"], r["code"]) for r in result["results"]] == [
        (s.payment.pk, "failed", "invalid"), (other.pk, "recorded", ""),
    ]
    assert Payment.objects.get(pk=s.payment.pk).status == "pending"
    assert Payment.objects.get(pk=other.pk).status == "paid_offline"
    assert list(ManualSettlement.objects.filter(payment__makerspace=s.space).values_list(
        "payment_id", flat=True)) == [other.pk]
    assert AuditLog.objects.filter(makerspace=s.space, action="payment.paid_offline").count() == 1
    assert AuditLog.objects.get(makerspace=s.space, action="payment.collection_sheet_recorded").meta == result["summary"]
    assert extra_used(s.space, KEY) == 2
