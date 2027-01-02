"""Finance and payee screens read the payout answers the server really gives (api-contract F4, F5)."""
from types import SimpleNamespace
from uuid import UUID

from apps.payments.event_payouts import dashboard, payee_workflow, serializers_responses, views_member

from .schema import answer_problems, as_json, fixture


class Rows:
    """The grouped ledger query: gives back whatever columns `dashboard.project` asks PostgreSQL for."""

    def __init__(self, currencies):
        self.currencies, self.columns = currencies, []

    def annotate(self, **columns):
        self.columns = [name for name in columns if name.startswith("sum_")]
        return self

    def values(self, *_names):
        return self

    def order_by(self, *_names):
        return [{"currency": row["currency"], **{name: row[name.removeprefix("sum_")] for name in self.columns}}
                for row in self.currencies]


def test_the_dashboard_fixture_has_exactly_the_figures_the_server_computes(monkeypatch):
    expected = fixture("payout-dashboard.json")
    monkeypatch.setattr(dashboard, "EventPayoutObligation", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_: Rows(expected["currencies"]))))
    answer = serializers_responses.FinanceDashboard(dashboard.project(SimpleNamespace(pk=1))).data
    assert as_json(answer) == expected
    assert answer_problems(serializers_responses.FinanceDashboard(), answer) == []


def review(kind, note=""):
    return SimpleNamespace(kind=kind, reason_code="routing_mismatch", note=note)


def payee(*reviews, **changes):
    newest_first = list(reversed(reviews))
    values = {"pk": UUID(int=7), "version": 2, "state": "current", "country": "IN", "method": "cash", "template_key": "cash",
              "template_version": 1, "details": '{"holder_name": "Private owner"}', "verified_at": None, "purge_due_at": None,
              "obligation": SimpleNamespace(state="open")}
    return SimpleNamespace(**{**values, **changes}, reviews=SimpleNamespace(
        order_by=lambda *_: SimpleNamespace(first=lambda: newest_first[0] if newest_first else None)))


def owner_context(monkeypatch, row):
    """The real member view, with only its database reads replaced."""
    obligation = SimpleNamespace(pk=UUID(int=5), makerspace_id=1, state="open")
    monkeypatch.setattr(views_member, "obligation", lambda *_args, **_kwargs: obligation)
    monkeypatch.setattr(views_member, "allowed_actions", lambda *_args, **_kwargs: ["read", "payee_submit"])
    monkeypatch.setattr(payee_workflow, "current", lambda *_args, **_kwargs: row)
    from apps.payments.event_payouts import templates
    enabled = frozenset({("IN", "cash", "cash", 1)})
    monkeypatch.setattr(templates, "configured_templates", lambda _pk: (enabled, frozenset()))
    return as_json(views_member.MemberPayeeView().get(None, obligation.pk).data)


def test_the_owner_reads_what_finance_asked_them_to_correct(monkeypatch):
    row = payee(review("verified"), review("correction_requested", "The holder name does not match."))
    answer = owner_context(monkeypatch, row)
    assert answer == fixture("payee-context-correction.json")
    assert answer_problems(serializers_responses.OwnerPayeeContext(), answer) == []


def test_an_answered_or_absent_request_is_not_shown(monkeypatch):
    asked = review("correction_requested", "Old request")
    for row in (payee(), payee(asked, state="superseded"), payee(asked, review("verified"), verified_at="2036-01-01T00:00:00Z"),
                payee(asked, obligation=SimpleNamespace(state="cancelled")), payee(asked, obligation=SimpleNamespace(state="settled"))):
        assert owner_context(monkeypatch, row)["payee"]["correction"] is None
    answer = owner_context(monkeypatch, None)
    assert answer["payee"] == {"state": "payee_not_requested"}
    assert answer_problems(serializers_responses.OwnerPayeeContext(), answer) == []


def test_finance_reads_why_a_hold_was_placed():
    from apps.payments.event_payouts.eligibility_models import PayoutHold
    placed = PayoutHold(pk=UUID(int=11), kind="eligibility", action="hold", reason_code="evidence_missing",
                        note="Waiting for the attendance sheet.")
    released = PayoutHold(pk=UUID(int=12), kind="eligibility", action="release", releases_id=placed.pk,
                          reason_code="evidence_reviewed")
    answer = as_json(serializers_responses.PayoutHoldRow([placed, released], many=True).data)
    assert answer == fixture("payout-holds.json")
    assert [answer_problems(serializers_responses.PayoutHoldRow(), row) for row in answer] == [[], []]


def test_exports_never_read_the_note():
    assert "correction" not in payee_workflow.projection(payee(review("correction_requested", "Private")))
