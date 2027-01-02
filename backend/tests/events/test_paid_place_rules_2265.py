"""Decision 2265, rules that need no database: no phone number, and every refusal becomes a visible reason."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.events import capacity, orders_seating
from apps.events.exceptions import DuplicateRegistration, EventInvalidTransition, RegistrationClosed, RegistrationRejected
from apps.events.hackathons.admission_inputs import AdmissionSelection, effective_contacts
from apps.events.host_waivers import HostWaiverRequired
from apps.events.models import EventRegistration
from apps.events.orders_context import filling_seat
from apps.events.orders_errors import OrderRefused


def test_a_registration_needs_no_phone_number():
    assert EventRegistration._meta.get_field("phone").clean("", None) == ""


def test_an_application_needs_no_phone_number():
    contacts = effective_contacts(NS(email="a@example.test", phone=""), AdmissionSelection({}))
    assert contacts == {"email": "a@example.test", "phone": ""}


@pytest.mark.parametrize("exc, form, email, problem", [
    (DuplicateRegistration("x"), None, "a@example.test", "already_registered"),
    (OrderRefused("already_registered", "x"), None, "a@example.test", "already_registered"),
    (RegistrationClosed("x"), None, "a@example.test", "closed"),
    (EventInvalidTransition("x"), None, "a@example.test", "closed"),
    (RegistrationRejected("x"), None, "a@example.test", "not_allowed"),
    (PermissionDenied(), None, "a@example.test", "not_allowed"),
    (HostWaiverRequired(), None, "a@example.test", "answers_needed"),
    (ValidationError({"code": "operation_required"}), {"schema_version": 2}, "a@example.test", "answers_needed"),
    (ValidationError({"custom_answers": "x"}), [{"id": "diet"}], "a@example.test", "answers_needed"),
    (ValidationError({"email": "x"}), None, "a@example.test", "contact_taken"),
    (ValidationError({"email": "x"}), None, "", "email_missing"),
    (ValidationError({"other": "x"}), None, "a@example.test", "try_again"),
    (RuntimeError("key service down"), None, "a@example.test", "try_again"),
    (OrderRefused("claim_invalid", "x"), None, "a@example.test", ""),
    (OrderRefused("claim_email_mismatch", "x"), None, "a@example.test", ""),
])
def test_every_refusal_has_a_reason(exc, form, email, problem):
    assert orders_seating.problem_code(exc, NS(event=NS(custom_form=form)), NS(email=email)) == problem
    assert problem in {"", *dict(orders_seating.PROBLEMS)}


def test_a_failed_buyer_place_is_kept_on_the_seat_and_audited_once(monkeypatch):
    saved, audits = [], []
    seat = NS(pk=5, order_id=7, makerspace="space", seating_problem="", buyer_seat=False, event=NS(custom_form=None),
              order=NS(buyer=NS(email="a@example.test")), save=lambda update_fields: saved.append(update_fields))
    monkeypatch.setattr(orders_seating, "transaction", NS(atomic=nullcontext))
    monkeypatch.setattr(orders_seating, "record", lambda actor, action, **kw: audits.append((action, kw["meta"])))
    monkeypatch.setattr("apps.events.orders_claims.fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    for _ in range(2):
        assert orders_seating.fill_buyer_seat(seat, actor=None) == "try_again"
    assert seat.seating_problem == "try_again" and seat.seating_checked_at is not None
    assert saved == [["seating_problem", "seating_checked_at", "buyer_seat"]] * 2
    assert seat.buyer_seat is True  # so the sweep tries it again, also on an order from before 1.0.0
    assert audits == [("event.seat_not_filled", {"order_id": 7, "seat_id": 5, "reason": "try_again"})]


def test_a_sold_place_is_never_queued_again_when_the_organiser_adds_approval_or_removes_places():
    event = NS(pk=1, registration_requires_approval=True)
    with filling_seat(NS(event_id=1)):
        assert capacity.fresh_registration_status(event) == "registered"
    with filling_seat(NS(event_id=2)):
        assert capacity.fresh_registration_status(event) == "pending_approval"
