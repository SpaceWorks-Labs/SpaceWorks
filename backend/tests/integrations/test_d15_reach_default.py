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
STAYS_OFF = [
    ("card_designs.card_notice", "event_card_issued", "members", "membership",
     ("membership", "events"), ("events.id_cards",)),
    ("members.capability", "member_capability_changed", "members", "membership", ("membership",), ()),
]
CARD = ("card_designs.card_notice", "programme_card_decided", "members", "membership",
        ("membership",), ("membership.id_programmes",))
# (row, context): the two staff queues of the list, then what stays off in the same families.
STAFF = [
    (("payments.l5", "refund_needs_check", "payments", "payments", (), ()), {"duplicate": True}),
    (("event.reimbursement.queue", "reimbursement.queue", "events", "events",
      ("events", "event_reimbursements"), ()), {"kind": "deadline_failed"}),
]
OTHER_STAFF = [
    (STAFF[0][0], {}),
    (STAFF[1][0], {"kind": "queue"}),
    (("payments.ledger", "refund_issued", "payments", "payments", (), ()), {}),
]
PEOPLE = {"member": SimpleNamespace(status="active", receives_notifications=True),
          "former": SimpleNamespace(status="revoked", receives_notifications=True),
          "never": None, "no account": None}


def _empty_database(monkeypatch, stored):
    """``stored`` maps a model label to the saved row a query for that model finds."""
    def fetch(self):
        if self._result_cache is None:
            row = stored.get(self.model._meta.label)
            fields = self._fields or ()
            self._result_cache = [] if row is None else [
                getattr(row, fields[0]) if len(fields) == 1 else row]

    def missing(self, *args, **kwargs):
        raise self.model.DoesNotExist

    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr(QuerySet, "exists", lambda self: self.model._meta.label in stored)
    monkeypatch.setattr(QuerySet, "count", lambda self: 0)
    monkeypatch.setattr(QuerySet, "get", missing)


def _world(monkeypatch, row, who, *, audience="requester", drop=(), stored=None):
    from apps.integrations import recipients_owners

    source_kind, event, feature, stream, modules, capabilities = row
    _empty_database(monkeypatch, stored or {})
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


LISTED = [*TOLD_AFTER_LEAVING, CARD]
MATRIX = "integrations.NotificationPreference"
CHANNEL = "integrations.ChannelConfiguration"


def _stored_off(row):
    return {MATRIX: SimpleNamespace(feature=row[2], enabled=False)}


@pytest.mark.parametrize("who", list(PEOPLE))
@pytest.mark.parametrize("row", TOLD_AFTER_LEAVING, ids=lambda row: row[1])
def test_own_money_and_claims_are_emailed_when_the_space_chose_nothing(monkeypatch, row, who):
    expected = [] if who == "no account" else ["email"]

    assert _channels(_world(monkeypatch, row, who)) == expected


@pytest.mark.parametrize("who", list(PEOPLE))
def test_an_id_card_decision_is_emailed_except_after_leaving(monkeypatch, who):
    expected = ["email"] if who in ("member", "never") else []

    assert _channels(_world(monkeypatch, CARD, who)) == expected


@pytest.mark.parametrize("who", ["member", "former", "never"])
@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_a_stored_off_is_respected(monkeypatch, row, who):
    assert _channels(_world(monkeypatch, row, who, stored=_stored_off(row))) == []


def _channel(enabled, personal=True):
    return {CHANNEL: SimpleNamespace(enabled=enabled, personal_enabled=personal, email_fallback=True)}


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_an_enabled_email_channel_without_a_box_still_sends(monkeypatch, row):
    assert _channels(_world(monkeypatch, row, "member", stored=_channel(True))) == ["email"]


@pytest.mark.parametrize(("enabled", "personal"), [(False, True), (True, False), (False, False)])
@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_a_disabled_email_channel_is_respected(monkeypatch, row, enabled, personal):
    assert _channels(_world(monkeypatch, row, "member", stored=_channel(enabled, personal))) == []


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_a_stored_on_box_sends(monkeypatch, row):
    on = {MATRIX: SimpleNamespace(feature=row[2], enabled=True)}

    assert _channels(_world(monkeypatch, row, "member", stored=on)) == ["email"]


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_a_personal_choice_without_email_is_respected(monkeypatch, row):
    chosen = SimpleNamespace(channels=["in_app"], email_fallback=False, event_overrides={})
    stored = {"notifications.NotificationPreference": chosen}

    assert _channels(_world(monkeypatch, row, "member", stored=stored)) == []


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_with_the_member_inbox_on_it_goes_both_ways(monkeypatch, row):
    with_inbox = (*row[:5], (*row[5], "notifications.member_inbox"))

    assert sorted(_channels(_world(monkeypatch, with_inbox, "member"))) == ["email", "in_app"]


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_the_email_module_and_the_module_of_the_matter_still_count(monkeypatch, row):
    with monkeypatch.context() as patch:
        assert _channels(_world(patch, row, "member", drop=("email",))) == []
    if row[4]:
        assert _channels(_world(monkeypatch, row, "member", drop=(row[4][-1],))) == []


@pytest.mark.parametrize("row", LISTED, ids=lambda row: row[1])
def test_an_unproven_address_gets_nothing(monkeypatch, row):
    envelope = _world(monkeypatch, row, "member")
    envelope.recipient.email_verified_at = None

    assert _channels(envelope) == []


@pytest.mark.parametrize("who", list(PEOPLE))
@pytest.mark.parametrize("row", STAYS_OFF, ids=lambda row: row[1])
def test_the_other_membership_matters_stay_off(monkeypatch, row, who):
    assert _channels(_world(monkeypatch, row, who)) == []


def _staff(monkeypatch, row, context, **options):
    from apps.integrations import staff_notifications

    envelope = _world(monkeypatch, row, "member", audience="staff", **options)
    envelope.context = context
    monkeypatch.setattr(staff_notifications, "staff_user_ids_for_feature", lambda *_, **_more: [8])
    return envelope


@pytest.mark.parametrize(("row", "context"), STAFF, ids=["duplicate refund", "travel step"])
def test_the_two_staff_queues_are_emailed_unless_the_space_said_no(monkeypatch, row, context):
    with monkeypatch.context() as patch:
        assert _channels(_staff(patch, row, context)) == ["email"]
    assert _channels(_staff(monkeypatch, row, context, stored=_stored_off(row))) == []


@pytest.mark.parametrize(("row", "context"), OTHER_STAFF, ids=["refund check", "queue count", "refund copy"])
def test_other_staff_notices_stay_off(monkeypatch, row, context):
    assert _channels(_staff(monkeypatch, row, context)) == []


@pytest.mark.parametrize(("stored", "expected"), [
    ({}, ["payments", "members", "events"]),
    ({MATRIX: SimpleNamespace(feature="payments", enabled=True)}, ["members", "events"]),
    ({CHANNEL: SimpleNamespace(enabled=True, personal_enabled=True)}, ["payments", "members", "events"]),
    ({CHANNEL: SimpleNamespace(enabled=False, personal_enabled=False)}, []),
])
def test_the_settings_screen_is_told_which_families_are_sent_by_default(monkeypatch, stored, expected):
    from apps.integrations.default_email import FEATURES, unchosen

    _empty_database(monkeypatch, stored)

    assert unchosen(SimpleNamespace(pk=1), FEATURES) == expected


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
