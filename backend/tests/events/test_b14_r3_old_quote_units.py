"""B14 r3 F3 and F4 without a database: an outdated quote is neither asked for nor shown in the new
currency, a moved refund share never names another space's refund, and a grown case is audited."""
import json
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.events import notices_r2_l2, quote_currency, service_payments
from apps.events.hackathons import admission_projection
from apps.payments import availability, refund_policy, refund_reversal, services_refund_cases
from apps.payments.models import Payment
from apps.tenant_migration import semantic_finance


class Charges:
    def __init__(self, statuses):
        self.statuses = statuses

    def filter(self, **filters):
        wanted = filters.get("status__in")
        return self if wanted is None else Charges([s for s in self.statuses if s in wanted])

    def exists(self):
        return bool(self.statuses)


@pytest.mark.parametrize("quoted_in, charges, due", [
    ("inr", [], False), ("jpy", [], False), ("kwd", [], True), ("inr", ["pending"], True),
])
def test_payment_is_asked_for_only_where_there_is_something_to_pay(monkeypatch, quoted_in, charges, due):
    monkeypatch.setattr(service_payments, "registration_amount", lambda row: row.quoted_amount)
    monkeypatch.setattr(availability, "charge_tracking_enabled", lambda makerspace, domain: True)
    monkeypatch.setattr(quote_currency, "space_currency", lambda makerspace: "kwd")
    monkeypatch.setattr(Payment, "objects", Charges(charges))
    row = SimpleNamespace(pk=1, status="registered", member_id=2, is_crew=False, quoted_amount=Decimal("500"),
                          quoted_currency=quoted_in, event=SimpleNamespace(makerspace=3))
    assert notices_r2_l2.payment_due(row) is due


@pytest.mark.parametrize("quoted_in, shown", [("inr", "inr"), ("", "usd")])
def test_a_quote_is_shown_in_the_currency_it_was_quoted_in(monkeypatch, quoted_in, shown):
    monkeypatch.setattr(admission_projection, "PublicEventSerializer",
                        lambda: SimpleNamespace(get_currency=lambda event: "usd"))
    registration = SimpleNamespace(
        ticket_type_id=None, name="Asha", email="a@example.test", phone="", quoted_amount=Decimal("500"),
        quoted_currency=quoted_in, discount_amount=Decimal("0"), invite_id=None, promo_code_id=None,
        host_waiver_id=None)
    application = SimpleNamespace(member_id=2, registration=registration, admission_draft=json.dumps({}), event=None)

    quote = admission_projection.owner_admission_projection(application, actor=SimpleNamespace(pk=2))["quote"]

    assert quote["currency"] == shown


def test_a_moved_refund_share_names_the_refund_at_its_new_id():
    pk_map = SimpleNamespace(lookup=lambda model, pk: {("Refund", 41): 7}[(model.__name__, pk)])

    moved = semantic_finance.remap_refund_snapshot({"shares": [{"refund_id": 41, "share": "4"}]}, pk_map)

    assert moved["shares"][0]["refund_id"] == 7


def test_a_case_grown_by_a_failed_refund_says_so_in_the_audit_log(monkeypatch):
    logged = []
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda payment, **_more: Decimal("10"))
    monkeypatch.setattr(services_refund_cases, "record_case",
                        lambda actor, action, case, **meta: logged.append((actor, action, meta)))
    case = SimpleNamespace(due_amount=Decimal("3"), policy_snapshot={}, save=lambda **_: None)

    refund_reversal._add_failed_amount(SimpleNamespace(currency="usd"), case,
                                       SimpleNamespace(amount=Decimal("4"), amends_id=5), "staff")

    assert logged == [("staff", "payment.refund_case_updated",
                       {"due_amount": "7.00", "reason_code": "provider_refund_failed"})]
