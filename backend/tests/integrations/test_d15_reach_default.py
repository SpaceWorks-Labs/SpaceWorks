"""Who each of the notices of 1 January reaches, through ``resolve()`` up to a real target.

The space has its default matrix, channel settings and capabilities. Its modules are the default ones plus ``email``,
``notifications`` and the module of the matter. The database is empty except for the person, so nothing is switched on
by a saved row.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.integrations import after_leaving, notification_resolution
from apps.makerspaces.capabilities import default_enabled_features
from apps.makerspaces.models import Makerspace, default_enabled_modules

# (source_kind, event, feature, stream, module of the matter, capabilities)
TOLD_AFTER_LEAVING = [
    ("payments.ledger", "refund_issued", "payments", "payments", (), ()),
    ("payments.refund_case", "refund_request_approved", "payments", "payments", (), ()),
    ("payments.refund_case", "refund_request_declined", "payments", "payments", (), ()),
    ("payments.refund_case", "refund_case_opened_member", "payments", "payments", (), ()),
    ("payments.price_drop", "price_drop_settled", "payments", "payments", (), ()),
    ("event.reimbursement", "reimbursement.deadline_failed", "events", "events",
     ("events", "event_reimbursements"), ()),
    ("members.lost_found", "lost_found_claim_declined", "members", "membership",
     ("membership",), ("membership.lost_found",)),
    ("members.guardian_consent", "guardian_consent_ended", "members", "membership",
     ("membership",), ("membership.minors",)),
]
MEMBERSHIP_MATTERS = [
    ("card_designs.card_notice", "programme_card_decided", "members", "membership",
     ("membership",), ("membership.id_programmes",)),
    ("card_designs.card_notice", "event_card_issued", "members", "membership",
     ("membership", "events"), ("events.id_cards",)),
    ("members.capability", "member_capability_changed", "members", "membership", ("membership",), ()),
]
STAFF = [
    ("payments.l5", "refund_needs_check", "payments", "payments", (), ()),
    ("event.reimbursement.queue", "reimbursement.deadline_failed", "events", "events",
     ("events", "event_reimbursements"), ()),
]
PEOPLE = {"member": SimpleNamespace(status="active", receives_notifications=True),
          "former": SimpleNamespace(status="revoked", receives_notifications=True),
          "never": None, "no account": None}


def _empty_database(monkeypatch):
    def fetch(self):
        if self._result_cache is None:
            self._result_cache = []

    def missing(self, *args, **kwargs):
        raise self.model.DoesNotExist

    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr(QuerySet, "exists", lambda self: False)
    monkeypatch.setattr(QuerySet, "count", lambda self: 0)
    monkeypatch.setattr(QuerySet, "get", missing)


def _world(monkeypatch, row, who, *, audience="requester", drop=()):
    from apps.integrations import recipients_owners

    source_kind, event, feature, stream, modules, capabilities = row
    _empty_database(monkeypatch)
    enabled = [key for key in {*default_enabled_modules(), "email", "notifications", *modules} if key not in drop]
    space = Makerspace(pk=1, name="Rivera", slug="rivera", enabled_modules=enabled,
                       enabled_features=[*default_enabled_features(), *capabilities])
    walk_in = who == "no account"
    user = User(pk=8, username="r", email="r@example.test", is_walk_in=walk_in,
                email_verified_at=None if walk_in else timezone.now())
    monkeypatch.setattr(Makerspace, "refresh_from_db", lambda *a, **k: None)
    monkeypatch.setattr(User, "refresh_from_db", lambda *a, **k: None)
    accounts = MagicMock()
    accounts.return_value.filter.return_value.exists.return_value = True
    for module in (after_leaving, recipients_owners):
        monkeypatch.setattr(module, "owner_accounts", accounts)
        monkeypatch.setattr(module, "owner_membership", lambda *_: PEOPLE[who])
    monkeypatch.setattr(notification_resolution, "source_eligible", lambda _envelope: True)
    return SimpleNamespace(
        pk=5, source_kind=source_kind, event=event, feature=feature, stream=stream, audience=audience, scope={},
        source_id="3", context={}, routing_snapshot={}, timing_policy="immediate", dedup_key="d15",
        recipient=user, recipient_id=8, makerspace=space, makerspace_id=1, refresh_from_db=lambda: None)


def _channels(envelope):
    return [target.channel for target in notification_resolution.resolve(envelope)]


@pytest.mark.parametrize("who", list(PEOPLE))
@pytest.mark.parametrize("row", TOLD_AFTER_LEAVING, ids=lambda row: row[1])
def test_own_money_and_claims_reach_who_left_or_never_joined_by_email(monkeypatch, row, who):
    expected = ["email"] if who in ("former", "never") else []

    assert _channels(_world(monkeypatch, row, who)) == expected


@pytest.mark.parametrize("row", TOLD_AFTER_LEAVING, ids=lambda row: row[1])
def test_the_email_module_and_the_module_of_the_matter_still_count(monkeypatch, row):
    with monkeypatch.context() as patch:
        assert _channels(_world(patch, row, "former", drop=("email",))) == []
    if row[4]:
        assert _channels(_world(monkeypatch, row, "former", drop=(row[4][-1],))) == []


@pytest.mark.parametrize("row", TOLD_AFTER_LEAVING, ids=lambda row: row[1])
def test_an_unproven_address_gets_nothing(monkeypatch, row):
    envelope = _world(monkeypatch, row, "former")
    envelope.recipient.email_verified_at = None

    assert _channels(envelope) == []


@pytest.mark.parametrize("who", list(PEOPLE))
@pytest.mark.parametrize("row", MEMBERSHIP_MATTERS, ids=lambda row: row[1])
def test_membership_matters_are_silent_in_a_default_space(monkeypatch, row, who):
    assert _channels(_world(monkeypatch, row, who)) == []


@pytest.mark.parametrize("row", STAFF, ids=lambda row: row[0])
def test_staff_notices_of_these_families_are_silent_in_a_default_space(monkeypatch, row):
    from apps.integrations import staff_notifications

    envelope = _world(monkeypatch, row, "member", audience="staff")
    monkeypatch.setattr(staff_notifications, "staff_user_ids_for_feature", lambda *_: [8])

    assert _channels(envelope) == []


@pytest.mark.parametrize("row", TOLD_AFTER_LEAVING, ids=lambda row: row[1])
def test_somebody_who_left_is_told_whom_to_ask_and_not_to_open_a_page(monkeypatch, row):
    from apps.payments import notifications_p2 as ledger
    from apps.payments import notifications_refund_cases as cases

    envelope = _world(monkeypatch, row, "former")
    paid = SimpleNamespace(id=3, amount="25.00", currency="EUR", name="Laser course")
    monkeypatch.setattr(ledger, "_row", lambda _: object())
    monkeypatch.setattr(ledger, "_refund", lambda *_: None)
    monkeypatch.setattr(ledger, "payment_subject", lambda *_, **__: paid)
    monkeypatch.setattr(cases, "_row", lambda _: object())
    monkeypatch.setattr(cases, "_subject", lambda *_: paid)
    usual = "Ask the staff." if row[0].startswith(("members.", "payments.price_drop")) else "Sign in to review it."

    rendered = after_leaving.openable(envelope, {"subject": "s", "text": usual, "html": "<p/>", "link": "/m/x"})

    assert rendered["link"] == "" and "Sign in" not in rendered["text"] and "staff" in rendered["text"]
