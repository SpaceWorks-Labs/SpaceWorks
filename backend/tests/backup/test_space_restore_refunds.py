"""Nobody gets both the money and the ticket back (backend-B16-r4 F1). The round trips need PostgreSQL 16."""
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db.models import Q
from django.utils import timezone

from apps.backup import space_restore_refunds as refunds
from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_stale as stale
from apps.backup import space_restore_subjects as subjects
from apps.backup.space_restore_plan import KEPT_LIVE, SpaceArchive, file_name, restorable_labels
from apps.payments.models import Payment

SPACE = SimpleNamespace(pk=1)
GONE = timezone.now() - timedelta(days=2)
ADA = SimpleNamespace(pk=70, display_name="Ada", username="ada")


def test_every_kind_of_charge_is_decided():
    """A new kind of charge must say what a restore does after its money was given back."""
    assert set(refunds.AFTER_REFUND) == set(Payment.SubjectType.values)
    for kind, (rule, why) in refunds.AFTER_REFUND.items():
        label = subjects.SUBJECT_MODELS[kind]
        assert why and rule in (refunds.ENDS, refunds.GATED, refunds.NAMED, refunds.KEPT), kind
        assert (rule == refunds.KEPT) == (label in KEPT_LIVE), kind
        assert (rule == refunds.ENDS) == (label in refunds.ENDINGS), kind


def test_every_ending_is_a_real_state_of_a_record_that_rolls_back():
    for label, ending in refunds.ENDINGS.items():
        meta = apps.get_model(label)._meta
        known = {value for value, _name in meta.get_field(ending.state).flatchoices}
        assert label in restorable_labels() and not set(ending.opened) & set(ending.ended)
        assert not known or {*ending.opened, *ending.ended} <= known, label
        assert all(live in ending.ended and back in ending.ended for live, back in ending.becomes), label
        for name in ending.copied:
            meta.get_field(name)
    for label, (parent, _column) in refunds.ENDS_WITH.items():
        assert parent in refunds.ENDINGS, label


def test_only_two_kinds_rely_on_a_gate():
    assert {kind for kind, (rule, _why) in refunds.AFTER_REFUND.items() if rule == refunds.GATED} == {
        "machine_service_request", "team_registration"}


class Table(list):
    """Rows as a manager that applies the module's own filters, so that a wrong one shows."""

    def _keep(self, row, name, value):
        path, _, test = name.rpartition("__")
        if test not in ("in", "isnull", "gt", "contains"):
            path, test = name, ""
        for part in path.split("__"):
            row = row.get(part) if isinstance(row, dict) else getattr(row, part, None)
        return {"in": lambda: row in value, "isnull": lambda: (row is None) == value,
                "contains": lambda: all(any(want.items() <= have.items() for have in row or []) for want in value),
                "gt": lambda: row > value, "": lambda: row == value}[test]()

    def _fits(self, row, given):
        if not isinstance(given, Q):
            return self._keep(row, *given)
        found = [self._fits(row, child) for child in given.children]
        return (any(found) if given.connector == Q.OR else all(found)) != given.negated

    def filter(self, *given, **where):
        return Table(row for row in self if self._fits(row, Q(*given, **where)))

    def exclude(self, *given, **where):
        return Table(row for row in self if not self._fits(row, Q(*given, **where)))

    select_related = select_for_update = lambda self, *_names: self  # noqa: E731
    order_by = lambda self, *_names: Table(sorted(self, key=lambda row: row.pk))  # noqa: E731
    exists = lambda self: bool(self)  # noqa: E731
    all = lambda self: self  # noqa: E731
    first = lambda self: self[0] if self else None  # noqa: E731
    get = lambda self, **where: self.filter(**where)[0]  # noqa: E731
    aggregate = lambda self, total: {"total": sum(row.amount for row in self)}  # noqa: E731

    def values_list(self, *names, flat=False):
        return [getattr(row, names[0]) if flat else tuple(getattr(row, name) for name in names) for row in self]


# money given back -> (refund amount and status, case status, reason and due amount, job held back, team held back)
GATES = {
    "nothing": (None, None, False, False),
    "refund": ((5, "succeeded"), None, True, True),
    "refund on its way": ((5, "pending"), None, True, True),
    "failed refund": ((5, "failed"), None, False, False),
    "case approved": (None, ("approved", "job_cancelled", 5), True, False),
    "job case open": (None, ("open", "job_cancelled", 5), True, False),
    "team case open": (None, ("open", "team_rejected", 5), True, True),
    "case declined": (None, ("declined", "team_rejected", 5), False, False),
    "price drop": ((2, "succeeded"), ("approved", "price_drop", 2), False, True),
}


@pytest.mark.parametrize("money", sorted(GATES))
def test_the_two_gates_hold_what_was_given_back(monkeypatch, money):
    """The real gates. A partly refunded team is held as well: that gate asks for the whole fee."""
    from apps.audit.models import AuditLog
    from apps.events.hackathons.team_payments import _team_balance_is_settled
    from apps.machines.job_money_gate import refunded, require_runnable
    from apps.machines.service_errors import ServiceInvalidTransition
    from apps.payments.models import Refund, RefundCase

    refund, case, job_held, team_held = GATES[money]
    payment = Payment(pk=1, makerspace_id=1, subject_type="machine_service_request", subject_id=9,
                      amount=Decimal("5.00"), currency="usd", status="paid_offline")
    shared = {"payment": payment, "separate_capture": False, "policy_snapshot": {}, "capture_payment_key": "",
              "amended_by": None}
    rows = {Payment: [payment], AuditLog: [],
            Refund: [SimpleNamespace(**shared, pk=1, amount=Decimal(refund[0]), status=refund[1])] if refund else [],
            RefundCase: [SimpleNamespace(**shared, pk=1, status=case[0], reason_code=case[1],
                                         due_amount=Decimal(case[2]))] if case else []}
    for model, found in rows.items():
        monkeypatch.setattr(model, "objects", Table(found))
    monkeypatch.setattr(Payment, "capture_flags", Table())
    job = SimpleNamespace(pk=9, makerspace_id=1, prepay=True, reprint_of=None, reprint_of_id=None)
    assert refunded(job) is job_held
    if job_held:
        with pytest.raises(ServiceInvalidTransition):
            require_runnable(job)
    else:
        require_runnable(job)
    assert _team_balance_is_settled(payment) is not team_held


def _live(label, pk, **fields):
    """An unsaved row; its relations are set without a database."""
    model, links = apps.get_model(label), {}
    for name in {field.name for field in model._meta.fields if field.is_relation} & set(fields):
        links[name] = fields.pop(name)
    row = model(pk=pk, **fields)
    for name, target in links.items():
        setattr(row, model._meta.get_field(name).attname, target.pk)
        row._state.fields_cache[name] = target
    return row


@pytest.fixture
def world(tmp_path, monkeypatch):
    """``run(archived, live, payments)``: a payment is (pk, kind, subject, refund status, case status)."""
    (tmp_path / "tenant").mkdir()
    (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))

    def run(archived, live, payments):
        tables = {label: Table() for label in (
            *refunds.ENDINGS, *refunds.ENDS_WITH, refunds.USED_HOURS, "payments.Payment", "payments.Refund",
            "payments.RefundCase")}
        for label, rows in live.items():
            tables[label] = Table(rows)
        for pk, kind, subject, refund, case in payments:
            payment = Payment(pk=pk, makerspace_id=1, subject_type=kind, subject_id=subject, amount=Decimal("5.00"),
                              currency="usd", status="paid_offline", subject_label="Paid")
            payment._state.fields_cache["member"] = ADA
            tables["payments.Payment"].append(payment)
            shared = {"pk": pk, "payment": payment, "payment_id": pk, "amended_by": None, "amount": Decimal("5.00")}
            if refund:
                tables["payments.Refund"].append(SimpleNamespace(**shared, status=refund))
            if case:
                tables["payments.RefundCase"].append(SimpleNamespace(**shared, status=case))
        archived = {"payments.Payment": {pk: {"status": "paid_offline"} for pk, *_rest in payments}, **archived}
        for label in {*refunds.ENDINGS, *archived, "events.EventOrder", refunds.USED_HOURS}:
            (tmp_path / "tenant" / file_name(label)).write_text(json.dumps(
                [{"pk": pk, "fields": fields} for pk, fields in archived.get(label, {}).items()]))
        for label, rows in tables.items():
            monkeypatch.setattr(apps.get_model(label)._meta, "base_manager", rows)
        archive, found = SpaceArchive(tmp_path), stale.StaleRows()
        refunds.ended_since(SPACE, archive, found)
        walk = skips.ArchiveSkips(stale=found)
        back = {(label, pk): walk.admit(apps.get_model(label), {"pk": pk, "fields": fields})
                for label, rows in archived.items() for pk, fields in rows.items() if label != "payments.Payment"}
        listed = {row["name"] + row["status"] + str(index): row["outcome"] for index, row in enumerate(
            subjects._payments(SPACE, archive, {}, found.explained))}
        return SimpleNamespace(found=found, back=back, outcomes=list(listed.values()), skipped=walk.counts())
    return run


EVENT = SimpleNamespace(pk=3, title="Workshop")
ROOM = SimpleNamespace(pk=5, name="Laser room")
# label, kind of charge, archived row, live end, its state field, name in the list
CASES = {
    "registration": ("events.EventRegistration", "event_registration", {"status": "registered", "version": 1},
                     {"status": "cancelled", "status_before_cancel": "registered", "cancelled_at": GONE, "version": 4,
                      "member": ADA, "event": EVENT}, "Workshop"),
    "day pass": ("makerspaces.GuestPass", "guest_pass", {"status": "active"},
                 {"status": "revoked", "revoked_at": GONE, "revoked_reason": "Moved", "holder": ADA,
                  "pass_date": GONE.date()}, str(GONE.date())),
    "booking": ("bookings.Booking", "booking", {"status": "confirmed"},
                {"status": "cancelled", "status_before_cancel": "confirmed", "cancelled_at": GONE,
                 "decision_reason": "Closed", "member": ADA, "space": ROOM}, "Laser room"),
    "membership": ("makerspaces.MakerspaceMembership", "makerspace_membership", {"status": "active", "user": 70},
                   {"status": "revoked", "revoked_at": GONE, "user": ADA}, ""),
    "application": ("makerspaces.MembershipRequest", "membership_request", {"state": "awaiting_payment"},
                    {"state": "canceled", "decided_at": GONE, "user": ADA, "makerspace_id": 1}, ""),
    "loan": ("hardware_requests.HardwareRequest", "loan_deposit", {"status": "accepted"},
             {"status": "expired", "closed_at": GONE, "requester": ADA}, ""),
    "project": ("events.HackathonSubmission", "submission_fee", {"state": "submitted", "version": 1},
                {"state": "withdrawn", "version": 3, "title": "Robot"}, "Robot"),
}
MONEY_BACK = {"refunded": ("succeeded", None), "being refunded": ("pending", None), "case open": (None, "open"),
              "case approved": (None, "approved"), "approval failed": ("failed", "approval_failed")}


@pytest.fixture
def no_restore_of_users(monkeypatch):
    monkeypatch.setattr(skips.ArchiveSkips, "_users", lambda self: set())


@pytest.mark.usefixtures("no_restore_of_users")
@pytest.mark.parametrize("case", sorted(CASES))
@pytest.mark.parametrize("money", sorted(MONEY_BACK))
def test_what_was_ended_and_refunded_comes_back_ended(world, case, money):
    label, kind, archived, live, name = CASES[case]
    state = refunds.ENDINGS[label].state
    result = world({label: {9: archived}}, {label: [_live(label, 9, **live)]}, [(1, kind, 9, *MONEY_BACK[money])])
    fields = result.back[label, 9]["fields"]
    assert fields[state] == live[state]
    assert all(fields[key] == value for key, value in live.items() if key in refunds.ENDINGS[label].copied)
    (row,) = result.found.report()["tickets_cancelled"]
    assert (row["pk"], row["name"], row["person"]) == (9, name, "" if case == "project" else "Ada") and row["kind"]
    assert result.outcomes == []  # named once, in the list that says what happens


@pytest.mark.usefixtures("no_restore_of_users")
@pytest.mark.parametrize("case", sorted(CASES))
@pytest.mark.parametrize("money", [(None, None), ("failed", None), (None, "declined"), (None, "withdrawn"), (None, "void")],
                         ids=["none", "failed", "declined", "withdrawn", "void"])
def test_an_ending_whose_money_was_kept_rolls_back_as_usual(world, case, money):
    label, kind, archived, live, _name = CASES[case]
    result = world({label: {9: archived}}, {label: [_live(label, 9, **live)]}, [(1, kind, 9, *money)])
    assert result.back[label, 9]["fields"] == archived and not result.found.tickets_cancelled and not result.outcomes


@pytest.mark.parametrize("ended", ["returned", "closed_with_issue"])
@pytest.mark.parametrize("money", [*sorted(MONEY_BACK), "deposit kept"])
def test_a_loan_returned_since_does_not_come_back_ready_for_pickup(world, ended, money):
    label, kind, archived, live, _name = CASES["loan"]
    result = world({label: {9: archived}}, {label: [_live(label, 9, **{**live, "status": ended})]},
                   [(1, kind, 9, *MONEY_BACK.get(money, (None, None)))])
    fields = result.back[label, 9]["fields"]
    if money == "deposit kept":
        assert fields == archived and not result.found.tickets_cancelled
    else:
        assert (fields["status"], fields["closed_at"]) == ("cancelled", GONE)
        assert list(result.found.changes[refunds.LOAN]) == [9]  # the label whose units are freed
        assert len(result.found.tickets_cancelled) == 1 and not result.outcomes


def test_the_pickup_sweep_is_told_that_a_returned_deposit_was_settled(world, monkeypatch):
    """The sweep skips a loan with exactly this record (``void_uncollected_deposit``)."""
    from apps.audit import services as audit

    label, kind, archived, live, _name = CASES["loan"]
    written = []
    monkeypatch.setattr(audit, "record", lambda actor, action, **facts: written.append((actor, action, facts["meta"])))
    for status, told in (("returned", True), ("expired", False)):
        row = _live(label, 9, **{**live, "status": status})
        row._state.fields_cache["makerspace"] = SPACE
        result = world({label: {9: archived}}, {label: [row]}, [(1, kind, 9, "succeeded", None)])
        written.clear()
        refunds.release_ended_loans(result.found.changes, SimpleNamespace(carries=lambda _label: False))
        assert written == ([(None, "loan.charge_checked", {
            "request_id": 9, "stage": "pickup_close", "subject_type": "loan_deposit",
            "deposit_release_assessed": True})] if told else [])


def test_a_refund_without_an_ending_says_that_it_comes_back_as_paid(world):
    label = "events.EventRegistration"
    live = _live(label, 9, status="registered", version=2, member=ADA, event=EVENT)
    result = world({label: {9: {"status": "registered"}}}, {label: [live]}, [(1, "event_registration", 9, "succeeded", None)])
    assert result.back[label, 9]["fields"] == {"status": "registered"}
    assert result.outcomes == [subjects.REFUNDED]


def test_a_cancelled_event_with_refunds_stays_cancelled(world):
    """Cancelling an event leaves its registrations as they were; the event itself must not come back open."""
    event = _live("events.Event", 3, status="cancelled", version=8, title="Workshop")
    going = _live("events.EventRegistration", 9, status="registered", member=ADA, event=event)
    order = _live("events.EventOrder", 4, event=event)
    for kind, subject in (("event_registration", 9), ("event_order", 4)):
        result = world({"events.Event": {3: {"status": "published", "version": 2}},
                        "events.EventRegistration": {9: {"status": "registered"}}},
                       {"events.Event": [event], "events.EventRegistration": [going], "events.EventOrder": [order]},
                       [(1, kind, subject, None, "open")])
        assert result.back["events.Event", 3]["fields"] == {"status": "cancelled", "version": 8}
        assert [row["name"] for row in result.found.tickets_cancelled] == ["Workshop"] and not result.outcomes


@pytest.mark.usefixtures("no_restore_of_users")
def test_a_refunded_term_or_application_keeps_the_membership_revoked(world):
    member = _live("makerspaces.MakerspaceMembership", 6, status="revoked", revoked_at=GONE, user=ADA,
                   makerspace_id=1, track="community")
    term = _live("makerspaces.MembershipTerm", 8, status="cancelled", membership=member, admission_request_id=9)
    granted = _live("makerspaces.MembershipRequest", 9, state="active", user=ADA, makerspace_id=1)
    for kind, subject in (("membership_term", 8), ("membership_request", 9)):
        result = world({"makerspaces.MakerspaceMembership": {6: {"status": "active", "user": 70}},
                        "makerspaces.MembershipRequest": {9: {"state": "awaiting_payment"}}},
                       {"makerspaces.MakerspaceMembership": [member], "makerspaces.MembershipTerm": [term],
                        "makerspaces.MembershipRequest": [granted]}, [(1, kind, subject, "succeeded", None)])
        assert result.back["makerspaces.MakerspaceMembership", 6]["fields"]["status"] == "revoked"
    # Paid and awaiting payment, the application would be granted a second time.
    assert result.back["makerspaces.MembershipRequest", 9]["fields"]["state"] == "revoked"


def test_an_application_whose_term_still_runs_is_granted_again(world):
    term = _live("makerspaces.MembershipTerm", 8, status="active", admission_request_id=9)
    granted = _live("makerspaces.MembershipRequest", 9, state="active", user=ADA, makerspace_id=1)
    result = world({"makerspaces.MembershipRequest": {9: {"state": "awaiting_payment"}}},
                   {"makerspaces.MembershipTerm": [term], "makerspaces.MembershipRequest": [granted]},
                   [(1, "membership_request", 9, "succeeded", None)])
    assert result.back["makerspaces.MembershipRequest", 9]["fields"]["state"] == "awaiting_payment"


@pytest.mark.parametrize("live_rows, comes_back", [
    ([(5, "consume", None), (6, "reverse", 5)], False), ([], False), ([(5, "consume", None)], True),
    ([(5, "consume", None), (6, "reverse", 5), (7, "consume", None)], True)],
    ids=["given back", "restored before", "still used", "used again"])
def test_the_plan_hours_of_a_cancelled_booking_come_back_only_while_it_uses_them(world, live_rows, comes_back):
    """After a first restore the live table has no row at all; the hours must not be used up then either."""
    label, kind, archived, live, _name = CASES["booking"]
    result = world({label: {9: archived}, refunds.USED_HOURS: {1: {"booking": 9}, 2: {"booking": 10}}},
                   {label: [_live(label, 9, **live)],
                    refunds.USED_HOURS: [SimpleNamespace(pk=pk, booking_id=9, entry=entry, reverses_id=reverses)
                                         for pk, entry, reverses in live_rows]},
                   [(1, kind, 9, "succeeded", None)])
    assert (result.back[refunds.USED_HOURS, 1] is not None) == comes_back
    assert result.back[refunds.USED_HOURS, 2] is not None
    assert result.skipped == ({} if comes_back else {refunds.USED_HOURS: 1})


def test_the_units_of_a_loan_that_comes_back_closed_are_freed(monkeypatch):
    """The real function without its transaction: per item, never more than is reserved, other loans untouched."""
    from apps.inventory.availability_shop_restore import release_closed_loans

    class Items(Table):
        def values_list(self, name):
            sums = {}
            for row in self:
                sums[getattr(row, name)] = sums.get(getattr(row, name), 0) + row.accepted_quantity
            return SimpleNamespace(annotate=lambda _sum: list(sums.items()))

        def filter(self, **where):
            return Items(super().filter(**where))

        order_by = lambda self: self  # noqa: E731

    class Stock(Table):
        select_for_update = lambda self: self  # noqa: E731

        def filter(self, **where):
            return Stock(super().filter(**where))

        def update(self, **values):
            for row in self:
                vars(row).update(values)

    def item(request, product, units):
        return SimpleNamespace(request_id=request, product_id=product, accepted_quantity=units)

    drill, saw, other = (SimpleNamespace(pk=pk, available_quantity=3, reserved_quantity=held)
                         for pk, held in ((1, 4), (2, 1), (3, 2)))
    for label, rows in (("hardware_requests.HardwareRequestItem", Items(
            [item(9, 1, 2), item(10, 1, 1), item(9, 2, 5), item(9, 3, 0), item(11, 3, 2), item(11, 1, 1)])),
            ("inventory.InventoryProduct", Stock([drill, saw, other]))):
        monkeypatch.setattr(apps.get_model(label)._meta, "base_manager", rows)
    assert release_closed_loans.__wrapped__([9, 10]) == 4
    assert [(row.available_quantity, row.reserved_quantity) for row in (drill, saw, other)] == [(6, 1), (4, 0), (3, 2)]


@pytest.fixture
def space(tmp_path):
    from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        person = make_user("refund-person")
        row, request = seed_space("refund-space", person)
        yield SimpleNamespace(row=row, person=person, request=request,
                              archive=lambda: build_space_archive(row, tmp_path / "archive"))


def _paid(space, kind, subject):
    return Payment.objects.create(makerspace=space.row, member=space.person, created_by=space.person, subject_type=kind,
                                  subject_id=subject, amount=Decimal("5.00"), currency="usd", status="paid_offline",
                                  subject_label="Paid")


def _give_back(space, payment, how):
    if how == "refunded":
        apps.get_model("payments.Refund").objects.create(
            payment=payment, amount=payment.amount, currency="usd", provider="manual", method="cash", status="succeeded",
            refunded_at=timezone.now(), settled_at=timezone.now(), created_by=space.person)
    elif how:
        apps.get_model("payments.RefundCase").objects.create(
            payment=payment, kind="due", area="events", reason_code="staff_cancelled", due_amount=payment.amount, status=how)


def _seed(space, case):
    """(row, live end) of one kind, with real rows."""
    from apps.encryption.preparation import prepare_tenants

    now = timezone.now()
    if case == "registration":
        row = apps.get_model("events.EventRegistration").objects.get(event__makerspace=space.row)
        return row, {"status": "cancelled", "status_before_cancel": row.status, "cancelled_at": GONE, "version": 4}
    if case == "day pass":
        row = apps.get_model("makerspaces.GuestPass").objects.create(
            makerspace=space.row, holder=space.person, kind="day", valid_from=now, valid_until=now + timedelta(hours=8),
            pass_date=now.date())
        return row, {"status": "revoked", "revoked_at": GONE, "revoked_by": space.person, "revoked_reason": "Moved"}
    if case == "booking":
        room = apps.get_model("bookings.BookableSpace").objects.create(makerspace=space.row, name="Room")
        with prepare_tenants((space.row.pk,)):
            row = apps.get_model("bookings.Booking").objects.create(
                space=room, name="Ada", email="ada@example.test", member=space.person, starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=1, hours=1))
        return row, {"status": "cancelled", "status_before_cancel": "confirmed", "cancelled_at": GONE}
    product = apps.get_model("inventory.InventoryProduct").objects.create(
        makerspace=space.row, name="Drill", total_quantity=5, available_quantity=3, reserved_quantity=2)
    apps.get_model("hardware_requests.HardwareRequestItem").objects.create(
        request=space.request, product=product, requested_quantity=2, accepted_quantity=2)
    type(space.request).objects.filter(pk=space.request.pk).update(status="accepted", accepted_at=now)
    space.request.refresh_from_db()
    return space.request, {"status": "returned" if case == "returned loan" else "expired", "closed_at": GONE}


KINDS = {"registration": "event_registration", "day pass": "guest_pass", "booking": "booking", "loan": "loan_deposit",
         "returned loan": "loan_deposit"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("how", ["refunded", "open", "approved", ""])
@pytest.mark.parametrize("case", sorted(KINDS))
def test_the_round_trip_of_an_ended_and_refunded_record(space, case, how):
    from apps.backup.space_restore_preview import compute_preview
    from tests.backup.test_person_projection import _restore

    row, end = _seed(space, case)
    before, payment = row.status, _paid(space, KINDS[case], row.pk)
    archive = space.archive()
    type(row)._base_manager.filter(pk=row.pk).update(**end)
    stock = apps.get_model("inventory.InventoryProduct").objects.filter(makerspace=space.row)
    if "loan" in case:  # the live space has the units on the shelf again
        stock.update(available_quantity=5, reserved_quantity=0)
    _give_back(space, payment, how)

    preview = compute_preview(space.row, archive)
    report = _restore(space.row, archive)

    row.refresh_from_db()
    if case == "returned loan":
        end["status"] = "cancelled"
    assert row.status == (end["status"] if how else before)
    assert len(preview["tickets_cancelled"]) == len(report["tickets_cancelled"]) == bool(how)
    assert preview["payments_without_subject"]["count"] == 0
    if how:
        assert all(getattr(row, name) == value for name, value in end.items())
    if "loan" in case:
        assert stock.values_list("available_quantity", "reserved_quantity").get() == ((5, 0) if how else (3, 2))


@pytest.mark.django_db(transaction=True)
def test_the_round_trip_of_plan_hours_restored_twice(space):
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
    from tests.backup.test_person_projection import _restore

    now, (row, end) = timezone.now(), _seed(space, "booking")
    term = MembershipTerm.objects.create(
        membership=MakerspaceMembership.objects.get(makerspace=space.row, user=space.person), status="active",
        plan=MembershipPlan.objects.create(makerspace=space.row, name="Monthly"),
        starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=29))
    hours = apps.get_model(refunds.USED_HOURS).objects
    facts = {"makerspace": space.row, "term": term, "booking": row, "kind": "booking", "minutes": 60}
    used, payment = hours.create(**facts, entry="consume"), _paid(space, "booking", row.pk)
    archive = space.archive()
    type(row)._base_manager.filter(pk=row.pk).update(**end)
    hours.create(**facts, entry="reverse", reverses=used)
    _give_back(space, payment, "refunded")
    for _time in range(2):
        _restore(space.row, archive)
        row.refresh_from_db()
        assert row.status == "cancelled" and not hours.filter(booking=row).exists()


@pytest.mark.django_db(transaction=True)
def test_the_round_trip_of_a_returned_loan_whose_deposit_was_partly_kept(space):
    from apps.hardware_requests.loan_charges_return import void_uncollected_deposit
    from apps.payments.models import Refund, RefundCase
    from tests.backup.test_person_projection import _restore

    row, end = _seed(space, "returned loan")
    payment = _paid(space, "loan_deposit", row.pk)
    archive = space.archive()
    type(row)._base_manager.filter(pk=row.pk).update(**end)
    now = timezone.now()
    Refund.objects.create(payment=payment, amount=Decimal("2.00"), currency="usd", provider="manual", method="cash",
                          status="succeeded", refunded_at=now, settled_at=now, created_by=space.person)
    _restore(space.row, archive)
    row.refresh_from_db()
    void_uncollected_deposit(row, None, stage="pickup_close")
    assert row.status == "cancelled" and not RefundCase.objects.filter(payment=payment).exists()


@pytest.mark.django_db(transaction=True)
def test_the_round_trip_of_a_refunded_ticket_that_is_still_valid(space):
    from tests.backup.test_person_projection import _restore

    row, _end = _seed(space, "registration")
    payment = _paid(space, "event_registration", row.pk)
    archive = space.archive()
    _give_back(space, payment, "refunded")
    report = _restore(space.row, archive)
    (listed,) = report["payments_without_subject"]["rows"]
    assert listed["outcome"] == subjects.REFUNDED and not report["tickets_cancelled"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("how", ["refunded", "open", ""])
def test_the_gates_read_the_money_that_stayed_after_the_restore(space, how):
    """Both gates only ask the payment, so the charge of a registration stands in for theirs."""
    from apps.events.hackathons.team_payments import _team_balance_is_settled
    from apps.machines.service_reprint_money import money_still_held
    from tests.backup.test_person_projection import _restore

    row, _end = _seed(space, "registration")
    payment = _paid(space, "event_registration", row.pk)
    archive = space.archive()
    _give_back(space, payment, how)
    if how == "open":
        payment.refund_cases.update(reason_code="team_rejected")
    _restore(space.row, archive)
    payment = Payment.objects.get(pk=payment.pk)
    assert money_still_held(payment) is _team_balance_is_settled(payment) is (not how)


@pytest.mark.django_db(transaction=True)
def test_the_round_trip_of_a_cancelled_event_and_a_revoked_member(space):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.backup.test_person_projection import _restore

    row, _end = _seed(space, "registration")
    event, member = row.event, MakerspaceMembership.objects.get(makerspace=space.row, user=space.person)
    type(event).objects.filter(pk=event.pk).update(status="published")
    payments = [_paid(space, "event_registration", row.pk), _paid(space, "makerspace_membership", member.pk)]
    archive = space.archive()
    type(event).objects.filter(pk=event.pk).update(status="cancelled")
    MakerspaceMembership.objects.filter(pk=member.pk).update(status="revoked", revoked_at=GONE)
    for payment in payments:
        _give_back(space, payment, "open")
    report = _restore(space.row, archive)
    event.refresh_from_db()
    member.refresh_from_db()
    assert (event.status, member.status, member.revoked_at) == ("cancelled", "revoked", GONE)
    assert len(report["tickets_cancelled"]) == 2
