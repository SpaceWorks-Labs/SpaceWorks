"""aud-privacy F3, F4 and decision 2025: the purge leaves no personal copy behind in a space."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import erasure_catalog
from apps.maintenance.incidents.models import Incident
from apps.makerspaces.account_profile_minors import is_minor_account
from apps.makerspaces.models import (
    GuardianConsent, GuardianConsentTerms, ImportedMember, InvitationRequest, MembershipRecord, MembershipRequest,
    MinorProfile,
)
from apps.makerspaces.models_lost_found import LostFoundItem
from apps.shop.models import ShopOrder
from tests.accounts import deletion_factories as f
from tests.accounts.account_factories import make_membership
from tests.accounts.test_account_purge import archived, run  # noqa: F401

pytestmark = pytest.mark.django_db
IMPORTED = ("name", "email", "phone", "state_code", "gstin", "staff_notes", "external_number")


def _imported(tenant, person, number, **links):
    return ImportedMember.objects.create(
        makerspace=tenant, name="Private Person", email=person.email, phone="123", state_code="32", gstin="GST",
        staff_notes="Private", external_number=number, **links)


def test_the_spaces_own_record_and_matched_import_rows_are_blanked(archived):  # noqa: F811
    tenant = f.space()
    membership = make_membership(archived, tenant, status="revoked")
    record = MembershipRecord.objects.create(makerspace=tenant, membership=membership, state_code="32", gstin="GST",
                                             staff_notes="Private")
    by_membership = _imported(tenant, archived, "7", membership=membership)
    by_invitation = _imported(tenant, archived, "8", invitation=MembershipRequest.objects.create(
        user=archived, makerspace=tenant, state="canceled"))
    someone_else = _imported(tenant, archived, "9")
    assert run(archived)["purged"] == 1
    for row in (record, by_membership, by_invitation, someone_else):
        row.refresh_from_db()
    assert record.state_code == record.gstin == record.staff_notes == ""
    assert {getattr(row, name) for row in (by_membership, by_invitation) for name in IMPORTED} == {""}
    assert someone_else.name == "Private Person", "a row that is not linked to the person is not theirs to erase"


@pytest.mark.parametrize("signed", [True, False])
def test_a_minors_birth_date_and_guardian_contacts_go_and_the_signed_consent_stays(archived, signed):  # noqa: F811
    tenant = f.space()
    born = (timezone.localdate() - timedelta(days=365 * 12)).isoformat()
    profile = MinorProfile.objects.create(makerspace=tenant, user=archived, date_of_birth=born,
                                          guardian_name="Parent", guardian_email="parent@example.test",
                                          guardian_phone="456")
    if signed:
        terms = GuardianConsentTerms.objects.create(makerspace=tenant, version="1", body="Terms")
        consent = GuardianConsent.objects.create(
            profile=profile, makerspace=tenant, terms=terms, terms_version="1", method="staff_recorded",
            signed_name="Parent", signed_at=timezone.now(), valid_until=timezone.now() + timedelta(days=30))
    assert run(archived)["purged"] == 1
    profile.refresh_from_db()
    assert profile.date_of_birth == profile.guardian_email == profile.guardian_phone == ""
    assert profile.guardian_name == ("Parent" if signed else "")
    assert is_minor_account(archived)
    if signed:
        consent.refresh_from_db()
        assert consent.signed_name == "Parent"


def test_an_invitation_request_from_the_deleted_address_is_blanked(archived):  # noqa: F811
    tenant = f.space()
    f.request(archived, tenant)
    theirs = InvitationRequest.objects.create(makerspace=tenant, name="Private", email=archived.email.upper(),
                                              phone="1", message="Private")
    other = InvitationRequest.objects.create(makerspace=tenant, name="Other", email="other@example.test")
    assert run(archived)["purged"] == 1
    theirs.refresh_from_db()
    other.refresh_from_db()
    assert theirs.name == theirs.email == theirs.phone == theirs.message == ""
    assert (other.name, other.email) == ("Other", "other@example.test")


def test_catalogued_rows_are_blanked_for_the_person_and_kept_for_others(archived):  # noqa: F811
    tenant, other = f.space(), f.identity()
    mine = Incident.objects.create(makerspace=tenant, kind="injury", title="Cut", involved_user=archived,
                                   involved_note="Private", occurred_at=timezone.now())
    theirs = Incident.objects.create(makerspace=tenant, kind="injury", title="Cut", involved_user=other,
                                     reporter=archived, involved_note="Other", occurred_at=timezone.now())
    bag = LostFoundItem.objects.create(makerspace=tenant, description="Bag", found_on=timezone.localdate(),
                                       claim_requested_by=archived, claim_note="Private", claimed_by=other, claimed_by_name="Other")
    assert run(archived)["purged"] == 1
    for row in (mine, theirs, bag):
        row.refresh_from_db()
    assert (mine.involved_note, mine.title) == ("", "Cut")
    assert theirs.involved_note == "Other"
    assert (bag.claim_note, bag.claimed_by_name) == ("", "Other")


def test_a_shop_order_keeps_its_total_and_loses_the_buyers_contacts(archived):  # noqa: F811
    tenant = f.space()
    order = ShopOrder.objects.create(makerspace=tenant, buyer=archived, guest_name="Private",
                                     guest_email=archived.email, total=100, currency="inr", pickup_code="P1", pricing_snapshot={"total": "100"})
    assert run(archived)["purged"] == 1
    order.refresh_from_db()
    assert order.guest_name == order.guest_email == "" and order.total == 100


def test_every_rule_runs_against_the_real_database(archived):  # noqa: F811
    """A path or column the database refuses would roll back the whole space, so each query runs here."""
    tenant = f.space()
    erasure_catalog.scrub_catalogued(archived, tenant.pk)
