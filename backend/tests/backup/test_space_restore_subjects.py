"""A kept payment keeps what it was for, or the preview names it (backend-B16-r2 F5, decision 2239)."""
import json
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import models

from apps.backup import space_restore_graph as graph
from apps.backup import space_restore_money as money
from apps.backup import space_restore_plan as plan
from apps.backup import space_restore_subjects as subjects
from apps.payments.models import Payment

# Records that roll back although they point at money that stays, and why nothing is split.
POINTS_AT_KEPT_MONEY = {
    "event_reimbursements.ClaimLine.finance_asset": "part of a travel claim, which the preview names",
    "events.MachineEventCostApproval.payment": "a decision about a charge, which has its own subject",
    "maintenance.IssueReport.payout_entry": "a paid repair, which the preview names",
    "makerspaces.MembershipRequest.admission_payment": "the payment's own subject, which the preview names",
    "payments.SponsorEventLink.sponsor": "where a sponsor is shown, not what it paid for",
    "procurement.ToBuyItem.source_shop_variant": "a shopping list entry, not a payment",
    "shop.ShopEventOffer.variant": "what an event sells, not what was sold",
}


def test_every_payment_subject_is_decided():
    assert set(subjects.SUBJECT_MODELS) == set(Payment.SubjectType.values)
    for label in subjects.SUBJECT_MODELS.values():
        assert label in plan.KEPT_LIVE or label in plan.restorable_labels(), label


def test_every_record_that_points_at_kept_money_is_decided():
    kept_money = (*money.MONEY_RECORDS, *money.MONEY_PARENTS)
    found = {f"{model._meta.label}.{fk.name}" for label in kept_money for model, fk in graph.inbound_edges(label)
             if model._meta.label in plan.restorable_labels()}
    assert found == set(POINTS_AT_KEPT_MONEY), ("keep the record with its money, or name it in space_restore_subjects.py: "
                                                f"{sorted(found ^ set(POINTS_AT_KEPT_MONEY))}")


def test_nothing_a_kept_subject_owns_is_left_behind():
    """An order kept without its lines, or a term without its history, would be split after all."""
    for label in money.SUBJECT_RECORDS:
        owned = {model._meta.label for model, fk in graph.inbound_edges(label)
                 if fk.remote_field.on_delete is models.CASCADE and model._meta.label in plan.restorable_labels()}
        # Hours used belong to the booking that used them, and it rolls back.
        owned -= {"bookings.IncludedHoursUsage"}
        assert not owned, f"{label} is kept but these parts of it roll back: {sorted(owned)}"


# Rolls back although it points at a kept subject, and why the two still agree.
POINTS_AT_KEPT_SUBJECT = {
    "bookings.IncludedHoursUsage.term": "hours used belong to the booking that used them, which rolls back too",
}


def test_every_record_that_points_at_a_kept_subject_is_decided():
    """A SET_NULL link says as much as CASCADE: a pause of a term rolled back without it (backend-B16-r3 F2)."""
    found = {f"{model._meta.label}.{fk.name}" for label in money.SUBJECT_RECORDS for model, fk in graph.inbound_edges(label)
             if model._meta.label in plan.restorable_labels()}
    assert found == set(POINTS_AT_KEPT_SUBJECT), sorted(found ^ set(POINTS_AT_KEPT_SUBJECT))


@pytest.fixture
def rows(monkeypatch):
    """One order with two lines, a seat and a hold, as the reference walk sees it."""
    links = {("events.EventOrderLine", "ticket_type"): {7: [71]}, ("events.EventOrderLine", "order"): {5: [71, 72]},
             ("events.EventOrderSeat", "order"): {5: [81]}, ("events.EventOrderSeat", "registration"): {9: [81]},
             ("events.EventCheckoutHold", "order"): {5: [91]}, ("events.EventOrder", "event"): {3: [5]}}

    class Rows:
        def __init__(self, label, pks=()):
            self.label, self.pks = label, pks

        def filter(self, **where):
            (name, values), = where.items()
            if name == "pk__in":
                return Rows(self.label, list(values))
            found = links.get((self.label, name.removesuffix("_id__in")), {})
            return Rows(self.label, [pk for value in values for pk in found.get(value, ())])

        def values_list(self, name, flat):
            return [5 for _pk in self.pks] if name == "order_id" else self.pks

    monkeypatch.setattr(graph, "foreign_pks", lambda *_args: set())
    monkeypatch.setattr(graph, "inbound_edges", lambda target: [
        (SimpleNamespace(_meta=apps.get_model(label)._meta, _base_manager=Rows(label)),
         apps.get_model(label)._meta.get_field(name))
        for label, name in links if apps.get_model(label)._meta.get_field(name).related_model._meta.label == target])
    return lambda gone: graph.resolve(1, {**{label: set() for label in plan.restorable_labels()}, **gone}, apply=False)


def test_an_order_goes_whole_or_not_at_all(rows):
    whole = {"events.EventOrder": {5}, "events.EventOrderLine": {71, 72}, "events.EventOrderSeat": {81},
             "events.EventCheckoutHold": {91}}
    for gone in ({"events.Event": {3}}, {"events.EventTicketType": {7}}):
        outcome = rows(gone)
        assert outcome.deleted == whole and not outcome.blocked, gone


def test_a_seat_whose_registration_goes_stays_with_its_order(rows):
    outcome = rows({"events.EventRegistration": {9}})
    assert not outcome.deleted and not outcome.blocked
    assert outcome.nulled == {"events.EventOrderSeat.registration": {81}}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("known", [True, False], ids=["event in the backup", "event newer than the backup"])
def test_a_ticket_order_paid_since_the_backup(tmp_path, known):
    from decimal import Decimal

    from django.utils import timezone

    from apps.backup.space_restore_preview import compute_preview
    from apps.events.models import Event, EventOrder, EventOrderLine
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.backup.test_person_projection import _restore
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        buyer = make_user("order-buyer")
        space, _request = seed_space("order-space", buyer)
        event = Event.objects.get(makerspace=space)
        if known:
            order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, currency="usd", total=20)
        archive = build_space_archive(space, tmp_path / "archive")
        if not known:
            event = Event.objects.create(makerspace=space, title="Later", created_by=buyer, starts_at=event.starts_at,
                                         ends_at=event.ends_at)
            order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, currency="usd", total=20)
        EventOrderLine.objects.create(order=order, kind="ticket", label="Entry", quantity=1, unit_amount=20, line_total=20)
        payment = Payment.objects.create(
            makerspace=space, member=buyer, created_by=buyer, subject_type="event_order", subject_id=order.pk,
            amount=Decimal("20.00"), currency="usd", status=Payment.Status.PAID_ONLINE, subject_label=event.title)
        EventOrder.objects.filter(pk=order.pk).update(status="paid", paid_at=timezone.now())

        listed = compute_preview(space, archive)["payments_without_subject"]
        _restore(space, archive)

        assert Payment.objects.get(pk=payment.pk).status == Payment.Status.PAID_ONLINE
        if known:
            order.refresh_from_db()
            assert order.status == "paid" and order.lines.count() == 1 and listed["count"] == 0
        else:
            assert not EventOrder.objects.filter(pk=order.pk).exists()
            (row,) = listed["rows"]
            assert (row["name"], row["amount"], row["outcome"]) == ("Later", "20.000", "removed")
            assert row["person"]


@pytest.mark.django_db(transaction=True)
def test_a_membership_term_paid_since_the_backup_stays(tmp_path):
    from datetime import timedelta

    from django.utils import timezone

    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.backup.test_person_projection import _restore
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        member = make_user("term-member")
        space, _request = seed_space("term-space", member)
        plan_row = MembershipPlan.objects.create(makerspace=space, name="Monthly")
        archive = build_space_archive(space, tmp_path / "archive")
        now = timezone.now()
        term = MembershipTerm.objects.create(
            membership=MakerspaceMembership.objects.get(makerspace=space, user=member), plan=plan_row,
            starts_at=now, ends_at=now + timedelta(days=30))
        _restore(space, archive)
        assert MembershipTerm.objects.filter(pk=term.pk, status="active").exists()


def test_the_preview_names_what_is_lost(monkeypatch, tmp_path):
    """A paid registration that goes, one that comes back unpaid, and one that did not move."""
    from apps.payments import models as payment_models

    (tmp_path / "tenant").mkdir()
    (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
    for label, stored in {
        "payments.Payment": [{"pk": 2, "fields": {"status": "pending"}}, {"pk": 3, "fields": {"status": "paid"}}],
        "events.EventRegistration": [{"pk": 20, "fields": {}}, {"pk": 30, "fields": {}}], "events.EventOrder": [],
    }.items():
        (tmp_path / "tenant" / plan.file_name(label)).write_text(json.dumps(stored))

    class Rows(list):
        def filter(self, **where):
            return Rows([pk for pk in (10,) if pk == where["pk"]]) if "pk" in where else self

        exclude = select_related = order_by = lambda self, *_args, **_kwargs: self
        values_list = lambda self, *_args, **_kwargs: []  # noqa: E731
        exists = lambda self: bool(self)  # noqa: E731

    person = SimpleNamespace(display_name="", username="ada")
    payments = [Payment(pk=pk, subject_type="event_registration", subject_id=subject, amount=5, currency="usd",
                        status="paid", subject_label="Workshop") for pk, subject in ((1, 10), (2, 20), (3, 30))]
    monkeypatch.setattr(Payment, "member", person)
    for model in (Payment, payment_models.Refund, payment_models.RefundCase):
        monkeypatch.setattr(model._meta, "base_manager", Rows(payments if model is Payment else []))
    from apps.events.models import EventOrder, EventRegistration
    monkeypatch.setattr(EventRegistration._meta, "base_manager", Rows())
    monkeypatch.setattr(EventOrder._meta, "base_manager", Rows())
    found = list(subjects._payments(SimpleNamespace(pk=1), plan.SpaceArchive(tmp_path), {}))
    assert [(row["person"], row["amount"], row["outcome"]) for row in found] == [
        ("ada", "5", "removed"), ("ada", "5", "older")]
