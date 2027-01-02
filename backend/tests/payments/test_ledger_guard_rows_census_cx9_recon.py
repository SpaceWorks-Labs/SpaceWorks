"""Real-row SQL refusal for every migration-reviewed protected ledger event."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401
from tests.payments.ledger_tables_cx9_recon import GUARDED

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger]

# A non-noop change to a protected fact, rather than a permitted state/retention column.
CHANGES = {
    "payment": ("amount", Decimal("99")), "manualsettlement": ("reference", "rewritten"),
    "refund": ("amount", Decimal("99")), "paymentdocument": ("number", "rewritten"),
    "financeattachment": ("staging_key", "rewritten"), "financeobjectcleanup": ("object_key", "rewritten"),
    "financeretentionpolicyrevision": ("receipt_days", 999), "payouteligibility": ("reason_code", "rewritten"),
    "payouthold": ("eligibility_revision", 999), "payoutexportbatchitem": ("remaining_minor", 999),
    "eventpayoutobligationrevision": ("sequence", 999), "eventpayeerevision": ("country", "US"),
    "eventpayeereview": ("sequence", 999), "eventpayoutentry": ("amount_minor", 999),
    "receiptallocationoverride": ("use_version", 999), "receiptallocation": ("use_version", 999),
    "ledgerentry": ("amount", Decimal("99")), "openingbalance": ("cash_amount", Decimal("99")),
    "eventfinancebudget": ("amount", Decimal("99")), "paymentdisputeevent": ("amount", Decimal("99")),
    "paymentdispute": ("provider_dispute_id", "rewritten"), "paymentclaim": ("amount", Decimal("99")),
    "settlementconfirmation": ("reference", "rewritten"), "paymentcaptureflag": ("provider_payment_id", "rewritten"),
    "paymentpaylink": ("token_digest", "b" * 64), "loanfeewaiver": ("reason", "rewritten"),
}
FINANCE = frozenset("financeattachment financeobjectcleanup financeretentionpolicyrevision payouteligibility payouthold "
    "payoutexportbatchitem eventpayoutobligation eventpayoutobligationrevision eventpayeerevision eventpayeereview "
    "eventpayoutentry receiptuse receiptallocationoverride receiptallocation".split())


def _model(name):
    return next(model for model in apps.get_app_config("payments").get_models()
                if model._meta.db_table == "payments_" + name)


def _ordinary(name):
    from tests.payments.test_manual_settlement_ledger import _settled
    space, actor, payment = _settled("recon-guard-row")
    now = timezone.now()
    common = {"makerspace": space}
    if name == "payment":
        return payment
    if name in {"manualsettlement", "paymentdocument"}:
        return _model(name).objects.get(payment=payment)
    if name == "refund":
        from tests.payments.test_offline_refunds import cash_deposit, payload
        from apps.payments.services_refunds_offline import record_offline_refund
        _s, staff, debt = cash_deposit("recon-guard-refund")
        return record_offline_refund(debt, actor=staff, **payload("1.00"))
    if name == "loanfeewaiver":
        from apps.hardware_requests.models import HardwareRequest
        loan = HardwareRequest.objects.create(makerspace=space, requester=payment.member,
                                              requester_username=payment.member.username)
        data = dict(request=loan, reason="Original waiver", created_by=actor)
    elif name == "pricediscount":
        data = dict(name="Original discount", audience="all_members", percent_bps=1000, created_by=actor)
    elif name == "ledgerentry":
        data = dict(kind="expense", domain="general", category="rent", method="cash", account="cash",
            amount=Decimal("3"), currency="usd", entry_date=now.date(), description="Original rent", created_by=actor)
    elif name == "openingbalance":
        data = dict(fy_start=now.date(), currency="usd", cash_amount=Decimal("3"), set_by=actor)
    elif name == "eventfinancebudget":
        from tests.events.checkin_helpers import make_event
        event = make_event(space)
        data = dict(event=event, event_id_snapshot=event.pk, amount=Decimal("3"), currency="usd", set_by=actor)
    elif name in {"paymentdispute", "paymentdisputeevent"}:
        dispute = _model("paymentdispute").objects.create(**common, payment=payment, provider="stripe",
            provider_dispute_id="dp_original", amount=Decimal("3"), currency="usd")
        if name == "paymentdispute":
            return dispute
        return _model(name).objects.create(dispute=dispute, status="open", provider_event_id="evt_original",
                                           amount=Decimal("3"))
    elif name == "paymentclaim":
        data = dict(payment=payment, claimant=payment.member, reference="ORIGINAL", paid_on=now.date(),
            amount=payment.amount, currency=payment.currency, status="rejected", decided_at=now, decided_by=actor)
    elif name == "paymentcaptureflag":
        data = dict(payment=payment, kind="duplicate", provider="stripe", provider_payment_id="pi_original",
                    resolution="acknowledged", resolved_at=now, resolved_by=actor)
    elif name == "paymentpaylink":
        data = dict(payment=payment, token_digest="a" * 64, expires_at=now + timedelta(days=1), created_by=actor)
    elif name == "settlementconfirmation":
        return _model(name).objects.create(payment=payment, method="cash", reference="original", received_at=now,
            amount=payment.amount, currency=payment.currency, proposed_by=actor, status="rejected", decided_at=now)
    else:
        raise AssertionError((name, "Missing reviewed real-row fixture"))
    return _model(name).objects.create(**common, **data)


def _finance(name, b):
    from tests.payments.event_payouts.conftest import domain_boundary
    from tests.payments.event_payouts.test_ledger import ready_payee
    if name == "financeattachment":
        return b.asset
    if name == "eventpayoutobligation":
        return b.obligation
    if name == "eventpayoutobligationrevision":
        return b.obligation.current_revision
    if name in {"financeobjectcleanup", "receiptuse", "receiptallocation"}:
        lookup = {"financeobjectcleanup": {"asset_id": b.asset.pk, "source_makerspace_id": b.space.pk},
                  "receiptuse": {"makerspace": b.space},
                  "receiptallocation": {"receipt_use__makerspace": b.space}}[name]
        row = _model(name).objects.filter(**lookup).first()
        assert row is not None, (name, "finance bundle must seed an actual row")
        return row
    payee = ready_payee(b) if name in {"eventpayeerevision", "eventpayeereview", "payoutexportbatchitem",
                                      "eventpayoutentry"} else None
    if name == "eventpayeerevision":
        return payee
    if name == "eventpayeereview":
        return _model(name).objects.get(payee_revision=payee)
    with domain_boundary(b):
        now = timezone.now()
        if name == "financeretentionpolicyrevision":
            data = dict(makerspace=b.space, policy_version=91, receipt_days=2555, actor=b.actor,
                        operation_id=uuid4(), command_digest="a" * 64, reason_code="original")
        elif name == "payouteligibility":
            data = dict(obligation=b.obligation, evidence_revision=91, status="eligible", reason_code="original")
        elif name == "payouthold":
            data = dict(obligation=b.obligation, eligibility_revision=1, kind="eligibility", action="hold",
                        actor=b.actor, reason_code="original", operation_id=uuid4())
        elif name == "receiptallocationoverride":
            use = _model("receiptuse").objects.get(makerspace=b.space)
            data = dict(receipt_use=use, use_version=91, operation_id=uuid4(), allocation_snapshot={},
                        total_minor=1, currency="INR", actor=b.actor, reason_code="original")
        elif name == "eventpayoutentry":
            data = dict(obligation=b.obligation, payee_revision=payee, eligibility_revision=1, amount_minor=1,
                        currency=b.obligation.currency, method="cash", reference="original", paid_at=now,
                        recorded_by=b.actor, operation_id=uuid4(), command_digest="a" * 64)
        elif name == "payoutexportbatchitem":
            batch = _model("payoutexportbatch").objects.create(makerspace=b.space, created_by=b.actor,
                operation_id=uuid4(), command_digest="a" * 64, selection_hash="b" * 64,
                expires_at=now + timedelta(hours=1))
            data = dict(batch=batch, obligation=b.obligation, obligation_version=1, payee_revision=payee,
                        payee_version=payee.version, remaining_minor=1)
        else:
            raise AssertionError((name, "Missing finance history fixture"))
        return _model(name).objects.create(**data)


def _raw_row(row):
    import json
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT to_jsonb(t) FROM {quote(row._meta.db_table)} t WHERE {quote(row._meta.pk.column)}=%s",
                       [row.pk])
        # Django's psycopg2 JSONB decoder returns text on a raw cursor; psycopg3
        # may already return a mapping. Compare the same complete JSON value.
        return [(json.loads(value) if isinstance(value, str) else value,)
                for (value,) in cursor.fetchall()]


@pytest.mark.parametrize("table,event", [(table, event) for table, events in sorted(GUARDED.items())
                                         for event in sorted(events)])
def test_each_guarded_history_class_refuses_the_exact_raw_event(table, event, request):
    name = table.removeprefix("payments_")
    row = _finance(name, request.getfixturevalue("finance_bundle")) if name in FINANCE else _ordinary(name)
    assert row._meta.db_table == table
    before = _raw_row(row)
    assert len(before) == 1
    quote = connection.ops.quote_name
    if event == "update":
        column, value = CHANGES[name]
        assert str(before[0][0][column]) != str(value)
        sql, params = f"UPDATE {quote(table)} SET {quote(column)}=%s WHERE {quote(row._meta.pk.column)}=%s", [value, row.pk]
    else:
        sql, params = f"DELETE FROM {quote(table)} WHERE {quote(row._meta.pk.column)}=%s", [row.pk]
    with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql, params)
    assert (getattr(failure.value.__cause__, "sqlstate", None)
            or getattr(failure.value.__cause__, "pgcode", None)) == "P0001"
    assert _raw_row(row) == before


def test_every_protected_update_has_an_independent_nonnoop_fact_mutation():
    assert {"payments_" + name for name in CHANGES} == {table for table, events in GUARDED.items() if "update" in events}
