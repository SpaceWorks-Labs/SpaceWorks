"""Guardian terms publish and guest-pass revoke have no finite-invocation proof (a named gap in
tests/census/test_service_exec_mounts_census_D09.py), so their effects are tested here: the row and its audit entry,
the guardians' notice, nothing left behind when a late step fails, and the refusal of strangers."""
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import DayPassProduct, GuardianConsentTerms, GuestPass
from apps.payments.models import Payment
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.admin_api.test_gap_lend2_guest_passes import issued_pass, space_for
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.guest_invite_help import known_here
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_minors_consent import _record, _setup
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)
PUBLISHED, REVOKED = "membership.guardian_terms_published", "membership.guest_pass_revoked"


def _recent(actor):
    client = APIClient()
    force_recent_authenticate(client, actor)
    return client


def _fail_the_audit_of(monkeypatch, action):
    record = audit.record

    def failing(actor, name, **kwargs):
        if name == action:
            raise RuntimeError("audit store gone")
        return record(actor, name, **kwargs)

    monkeypatch.setattr(audit, "record", failing)


def _terms_world(slug):
    space, staff, child = _setup(slug)
    guardian = user(f"{slug}-guardian")
    _record(space, staff, child, guardian_user=guardian)
    return space, staff, guardian


def _state(space, guardian):
    return (list(GuardianConsentTerms.objects.filter(makerspace=space).order_by("pk")
                 .values_list("version", "is_active")),
            AuditLog.objects.filter(makerspace=space, action=PUBLISHED).count(),
            NotificationEnvelope.objects.filter(recipient=guardian).count())


def test_publishing_terms_writes_the_row_and_audit_and_asks_the_guardian_again():
    space, staff, guardian = _terms_world("ume-terms")
    _versions, audits, notices = _state(space, guardian)
    url = reverse("admin-guardian-terms", args=[space.pk])
    assert _recent(staff).post(url, {"version": "v2", "body": "New text."}, format="json").status_code == 201
    assert _state(space, guardian) == ([("v1", False), ("v2", True)], audits + 1, notices + 1)


def test_a_publish_that_fails_at_its_audit_entry_leaves_the_old_text_and_asks_nobody(monkeypatch):
    space, staff, guardian = _terms_world("ume-terms-late")
    before = _state(space, guardian)
    _fail_the_audit_of(monkeypatch, PUBLISHED)
    with pytest.raises(RuntimeError):
        _recent(staff).post(reverse("admin-guardian-terms", args=[space.pk]),
                            {"version": "v2", "body": "New text."}, format="json")
    assert _state(space, guardian) == before


def test_strangers_cannot_publish_terms():
    space, _staff, guardian = _terms_world("ume-terms-strangers")
    other = space_for("ume-terms-other")
    before = _state(space, guardian)
    url = reverse("admin-guardian-terms", args=[space.pk])
    body = {"version": "v2", "body": "New text."}
    assert APIClient().post(url, body, format="json").status_code == 401
    for stranger in (user("ume-terms-plain"), staff_account(other, "ume-terms-foreign", "space_manager")):
        assert _recent(stranger).post(url, body, format="json").status_code in (403, 404)
    assert _state(space, guardian) == before


def _sold_day_pass(tag):
    space = space_for(tag)
    staff, _pass_id, _guest = issued_pass(space, tag)
    product = DayPassProduct.objects.create(makerspace=space, name="Paid day", amount=Decimal("12.00"), currency="usd")
    guest = known_here(space, user(f"{tag}-buyer"))
    sold = staff.post(reverse("admin-guest-pass-sale", args=[space.pk]),
                      {"holder_email": guest.email, "product_id": product.pk}, format="json")
    assert sold.status_code == 201, sold.data
    row = GuestPass.objects.get(pk=sold.json()["pass_id"])
    charge = Payment.objects.get(subject_type=Payment.SubjectType.GUEST_PASS, subject_id=row.pk)
    assert charge.status == Payment.Status.PENDING
    return space, staff, row, charge


def _pass_state(row, charge):
    row.refresh_from_db()
    charge.refresh_from_db()
    return (row.status, row.revoked_at is not None, charge.status,
            AuditLog.objects.filter(action=REVOKED, target_id=str(row.pk)).count())


def test_revoking_a_sold_pass_cancels_its_charge_and_audits_once():
    space, staff, row, charge = _sold_day_pass("ume-revoke")
    url = reverse("admin-guest-pass-revoke", args=[space.pk, row.pk])
    assert staff.post(url, {"reason": "left"}, format="json").status_code == 200
    assert _pass_state(row, charge) == ("revoked", True, Payment.Status.CANCELED, 1)


def test_a_revoke_that_fails_at_its_audit_entry_keeps_the_pass_and_its_charge(monkeypatch):
    space, staff, row, charge = _sold_day_pass("ume-revoke-late")
    _fail_the_audit_of(monkeypatch, REVOKED)
    with pytest.raises(RuntimeError):
        staff.post(reverse("admin-guest-pass-revoke", args=[space.pk, row.pk]), {"reason": "left"}, format="json")
    assert _pass_state(row, charge) == ("issued", False, Payment.Status.PENDING, 0)


def test_strangers_cannot_revoke_a_pass():
    space, _staff, row, charge = _sold_day_pass("ume-revoke-strangers")
    other = space_for("ume-revoke-other")
    url = reverse("admin-guest-pass-revoke", args=[space.pk, row.pk])
    assert APIClient().post(url, {}, format="json").status_code == 401
    for stranger in (user("ume-revoke-plain"), staff_account(other, "ume-revoke-foreign", "space_manager")):
        assert authenticated_client(stranger).post(url, {}, format="json").status_code in (403, 404)
    assert _pass_state(row, charge) == ("issued", False, Payment.Status.PENDING, 0)
