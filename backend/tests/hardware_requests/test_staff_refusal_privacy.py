"""Accepting, proposing, renewing, booking and registering for somebody: who reads the exact personal reason.

A colleague without `manage_members` gets `lending_rules`; a member manager, and the person themself, the exact code.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.events import services as events
from apps.hardware_requests import workflow
from apps.hardware_requests.lending_privacy import LendingRulesNotMet
from apps.hardware_requests.models import HardwareRequest
from apps.presence.guard import MemberPresenceRequired
from tests.account_split_g2_helpers import staff_for_actions
from tests.accounts.account_factories import make_membership
from tests.events.ticketing_helpers import account, event_space, open_event
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.test_borrow_from_home_f9 import _space, _submit
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client, make_member, make_product

pytestmark = pytest.mark.django_db


def _colleague(space, name, *actions):
    person, _ = staff_for_actions(space, name, actions)
    assert not rbac.can(person, rbac.Action.MANAGE_MEMBERS, space.pk)
    return person


def _pending(borrower_name):
    space = _space()
    borrower = user(borrower_name)
    make_membership(borrower, space)
    assert _submit(space, borrower, make_product(space, "Lathe")).status_code == 201
    return space, borrower, HardwareRequest.objects.get()


def _restrict(person):
    type(person).objects.filter(pk=person.pk).update(access_status="restricted")


def _accept(staff, request):
    return authenticated_client(staff).post(
        reverse("hardware_requests:request-accept", args=[request.pk]), {}, format="json")


def test_accepting_for_a_restricted_borrower_is_neutral_without_the_right_and_exact_with_it():
    space, borrower, request = _pending("accept-restricted")
    _restrict(borrower)
    refused = _accept(_colleague(space, "accept-only", rbac.Action.ACCEPT_REQUEST), request)
    assert (refused.status_code, refused.data["code"]) == (403, "lending_rules")
    assert "good standing" not in str(refused.data)
    exact = _accept(make_member("accept-manager", space), request)
    assert exact.status_code != 200 and "good standing" in str(exact.data)
    request.refresh_from_db()
    assert request.status == "pending_approval"


def test_accepting_after_a_deletion_request_is_neutral_without_the_right():
    space, borrower, request = _pending("accept-leaving")
    type(borrower).objects.filter(pk=borrower.pk).update(deletion_requested_at=timezone.now())
    refused = _accept(_colleague(space, "accept-leaving-staff", rbac.Action.ACCEPT_REQUEST), request)
    assert (refused.status_code, refused.data["code"]) == (403, "lending_rules")
    assert "deletion" not in str(refused.data)


def test_a_staff_renewal_is_neutral_without_the_right_and_exact_with_it():
    space, member, _, _, loan, _, _ = setup_loan("renew-privacy")
    colleague = _colleague(space, "renew-colleague", rbac.Action.ACCEPT_REQUEST)
    _restrict(member)
    loan.refresh_from_db()
    with pytest.raises(LendingRulesNotMet):
        workflow.renew_loan(colleague, loan, staff=True)
    with pytest.raises(ValidationError, match="borrower_restricted"):
        workflow.renew_loan(make_member("renew-privacy-manager", space), loan, staff=True)


@pytest.mark.django_db(transaction=True)
def test_a_proposal_for_a_member_who_left_is_neutral_for_the_event_delegate():
    from apps.events.models import EventRegistration
    from apps.makerspaces.models import MakerspaceMembership
    from tests.encryption.conftest import enabled_encryption
    from tests.events.staff_grant_helpers import grant_fixture

    space, _, delegate, event, _ = grant_fixture("manage_registrations")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"membership", "member_accounts"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    borrower = account("proposal-left")
    make_membership(borrower, space)
    registration = EventRegistration.objects.create(event=event, member=borrower, name="Borrower",
                                                    email=borrower.email, phone="12345678", status="registered")
    MakerspaceMembership.objects.filter(user=borrower, makerspace=space).update(status="revoked")
    product = make_product(space, is_public=True)
    with enabled_encryption():
        response = authenticated_client(delegate).post(
            reverse("hardware_requests:contextual-request-staff", args=[space.pk]),
            {"operation_id": str(uuid4()), "event_registration_id": registration.pk,
             "items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "workshop"}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "lending_rules")
    assert not HardwareRequest.objects.exists()


def test_registering_a_restricted_person_is_neutral_without_the_right_and_exact_with_it():
    space = event_space("register-privacy")
    event, person = open_event(space), account("register-privacy-person")
    _restrict(person)
    person.refresh_from_db()
    with pytest.raises(LendingRulesNotMet):
        events.register(event, member=person, staff_registration=True,
                        actor=_colleague(space, "register-colleague", rbac.Action.MANAGE_EVENTS))
    with pytest.raises(MemberPresenceRequired):
        events.register(event, member=person, staff_registration=True, actor=make_member("register-manager", space))
    assert not event.registrations.exists()


def test_booking_for_a_paused_member_is_neutral_without_the_right_and_exact_for_the_member(monkeypatch):
    from apps.bookings import services
    from apps.makerspaces import membership_freeze
    from apps.presence.guard import MembershipPaused
    from tests.bookings.test_staff_tools_helpers import NOW, world

    w = world(monkeypatch)
    monkeypatch.setattr(membership_freeze, "is_frozen", lambda membership: True)
    start = NOW + timedelta(days=4)
    window = {"member": w.member, "starts_at": start, "ends_at": start + timedelta(hours=1),
              "custom_answers": {"purpose": "Other"}}
    with pytest.raises(LendingRulesNotMet):
        services.create_booking(w.resource, actor=w.grantee, **window)
    with pytest.raises(MembershipPaused):
        services.create_booking(w.resource, actor=w.member, **window)
    assert w.resource.bookings.count() == 1
