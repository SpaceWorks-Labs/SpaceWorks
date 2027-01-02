"""d15 review R2: a notice has to arrive, so each kind is checked through its own eligibility, in the state it is sent."""
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.integrations.notification_sources import source_eligible

SPACE = SimpleNamespace(pk=1, name="Rivera Lab", slug="rivera")


def _envelope(source_kind, event, *, recipient=8, audience="requester", context=None, revision="1"):
    return SimpleNamespace(source_kind=source_kind, event=event, source_id="3", makerspace_id=1, recipient_id=recipient,
                           recipient=SimpleNamespace(pk=recipient), audience=audience, context=context or {},
                           revision=revision)


def _rows(row):
    """A queryset that finds ``row`` however it is narrowed."""
    rows = MagicMock()
    for chain in (rows, rows.select_related.return_value):
        chain.filter.return_value.first.return_value = row
    return rows


def _card_world(monkeypatch, card):
    from apps.card_designs import holders
    from apps.id_programmes.holders import standing

    spec = SimpleNamespace(model=lambda: SimpleNamespace(objects=_rows(card)), account_id=lambda row: row.user_id,
                           standing=standing)
    monkeypatch.setattr(holders, "registered", lambda: {"programme_card": spec})


@pytest.mark.parametrize(("status", "expected"), [
    ("approved", True), ("rejected", True), ("revoked", True), ("pending", False),
])
def test_a_card_decision_reaches_the_holder(monkeypatch, status, expected):
    _card_world(monkeypatch, SimpleNamespace(user_id=8, status=status, expires_at=None))
    envelope = _envelope("card_designs.card_notice", "programme_card_decided",
                         context={"holder_kind": "programme_card"})

    assert source_eligible(envelope) is expected


@pytest.mark.parametrize(("status", "expected"), [("approved", True), ("revoked", False), ("rejected", False)])
def test_a_ready_card_is_not_announced_once_it_is_no_longer_one(monkeypatch, status, expected):
    _card_world(monkeypatch, SimpleNamespace(user_id=8, status=status, expires_at=None))

    assert source_eligible(_envelope("card_designs.card_notice", "card_issued",
                                     context={"holder_kind": "programme_card"})) is expected


@pytest.mark.parametrize(("card", "expected"), [(None, True), (SimpleNamespace(user_id=8, status="pending"), False)])
def test_a_deleted_request_is_told_while_it_stays_deleted(monkeypatch, card, expected):
    _card_world(monkeypatch, card)
    envelope = _envelope("card_designs.card_notice", "programme_card_decided",
                         context={"holder_kind": "programme_card", "removed": True})

    assert source_eligible(envelope) is expected


@pytest.mark.parametrize(("stored", "expected"), [(True, True), (False, False)])
def test_a_changed_permission_reaches_the_member(monkeypatch, stored, expected):
    from apps.makerspaces import notifications_capability as notices

    row = SimpleNamespace(user_id=8, can_refer=stored, can_verify=False, makerspace=SPACE)
    monkeypatch.setattr(notices.rbac, "scope_notification_policy", lambda *_, **__: _rows(row))
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *_: True)

    assert source_eligible(_envelope(notices.KIND, notices.EVENT,
                                     context={"field": "can_refer", "value": True})) is expected


@pytest.mark.parametrize(("member", "expected"), [(8, True), (9, False)])
def test_money_recorded_as_dealt_with_reaches_the_member(monkeypatch, member, expected):
    from apps.payments.price_drop import notices

    payment = SimpleNamespace(member_id=member, makerspace=SPACE)
    monkeypatch.setattr(notices, "scoped", lambda *_: _rows(payment))
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)

    assert source_eligible(_envelope(notices.SOURCE, notices.EVENT, context={"payment_id": 7})) is expected


def test_money_recorded_as_dealt_with_needs_no_module(monkeypatch):
    from apps.integrations.recipients_selection import feature_available

    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *_: False)
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda *_: False)

    assert feature_available(SPACE, "payments", source_kind="payments.price_drop", event="price_drop_settled")


@pytest.mark.parametrize("audience", ["staff", "requester"])
def test_a_double_refund_reaches_finance_staff_only(monkeypatch, audience):
    from apps.payments import notifications_l5 as notices

    monkeypatch.setattr(notices, "_payment", lambda _envelope: SimpleNamespace(member_id=8))
    envelope = _envelope(notices.SOURCE, "refund_needs_check", audience=audience, context={"duplicate": True})

    assert source_eligible(envelope) is (audience == "staff")


@pytest.mark.parametrize(("status", "expected"), [("open", True), ("paid", False)])
def test_a_failed_hosting_payment_reaches_the_billing_contact_while_the_bill_is_open(monkeypatch, status, expected):
    from apps.managed_hosting import billing_notices as notices

    invoice = SimpleNamespace(pk=3, makerspace_id=1, status=status, due_on="2027-01-20")
    receipt = SimpleNamespace(target_id="3", meta={"kind": "payment_failed", "revision": "2027-01-20:s1",
                                                  "manager_ids": [8]})
    monkeypatch.setattr(notices, "_receipt", lambda _pk: receipt)
    monkeypatch.setattr(notices.HostingInvoice, "objects", _rows(invoice))
    monkeypatch.setattr(notices, "plans_enabled", lambda: True)
    monkeypatch.setattr(notices, "is_hosted", lambda _pk: True)
    monkeypatch.setattr(notices, "recipients", lambda _row: ({8}, set()))

    assert source_eligible(_envelope(notices.SOURCE, "hosting_invoice_payment_failed", audience="staff",
                                     context={"receipt_id": 4})) is expected


@pytest.mark.parametrize(("revision", "expected"), [("5", True), ("6", False)])
def test_a_given_up_step_reaches_the_claimant(monkeypatch, revision, expected):
    from apps.event_reimbursements import notices

    row = SimpleNamespace(version=5, state="offered")
    event = SimpleNamespace(makerspace_id=1, makerspace=SPACE, status="published")
    monkeypatch.setitem(notices.MODELS, "award", SimpleNamespace(objects=_rows(row)))
    monkeypatch.setattr(notices, "coordinates", lambda _row: ("award", event, 8))
    for name in ("is_servable", "eligible_owner", "module_enabled"):
        monkeypatch.setattr(notices, name, lambda *_: True)

    assert source_eligible(_envelope("event.reimbursement", "reimbursement.deadline_failed", revision=revision,
                                     context={"kind": "deadline_failed", "subject_kind": "award"})) is expected


@pytest.mark.parametrize(("reviewer", "expected"), [(8, True), (9, False)])
def test_a_given_up_step_reaches_a_reviewer(monkeypatch, reviewer, expected):
    from apps.event_reimbursements import queue_notices as notices

    programme = SimpleNamespace(version=2, event=SimpleNamespace(makerspace=SPACE))
    monkeypatch.setattr(notices.rbac, "scope_notification_policy", lambda *_, **__: _rows(programme))
    monkeypatch.setattr(notices.ReimbursementProgramme, "objects", MagicMock())
    monkeypatch.setattr(notices, "reviewers", lambda *_: [SimpleNamespace(pk=reviewer)])
    for name in ("is_servable", "module_enabled", "authorized"):
        monkeypatch.setattr(notices, name, Mock(return_value=True))

    assert source_eligible(_envelope("event.reimbursement.queue", "reimbursement.queue", audience="staff",
                                     revision="2", context={"kind": "deadline_failed"})) is expected
