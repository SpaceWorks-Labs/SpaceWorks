"""backend-B21 F2 (PostgreSQL): one member's export holds their shop, donation, machine and record rows, never another's."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.account_deletion_discovery import tenant_ids
from apps.accounts.models_pii_access import PlatformPiiAccessGrant
from apps.data_export.subject_services import create_subject_export
from apps.events.mentoring.models_queue import MentorProfile
from apps.events.models import Event, EventRoleAssignment
from apps.integrations.models_contract import NotificationEnvelope
from apps.inventory.models import InventoryWatch
from apps.machines.models import Machine, MachineSession, MachineType
from apps.makerspaces.models import MakerspaceMembership, MembershipRecord
from apps.makerspaces.models_minors import GuardianConsent, GuardianConsentTerms, MinorProfile
from apps.payments.models import Donation
from apps.shop.models import ShopOrder
from tests.data_export.test_subject_access import files_for, subject_setup  # noqa: F401
from tests.return_helpers import make_product

pytestmark = pytest.mark.django_db(transaction=True)


def _rows_for(user, space, tag):
    membership = MakerspaceMembership.objects.get(user=user, makerspace=space)
    ShopOrder.objects.create(makerspace=space, buyer=user, guest_name=f"{tag}-BUYER", currency="usd",
                             pickup_code=f"B21-{tag}", status_secret=f"{tag}-SECRET")
    Donation.objects.create(makerspace=space, donor=user, donor_name=f"{tag}-DONOR", donor_email=user.email,
                            amount=Decimal(5), currency="usd", access_secret=f"{tag}-SECRET", created_by=user)
    MembershipRecord.objects.update_or_create(membership=membership, makerspace=space,
                                              defaults={"staff_notes": f"{tag}-STAFFNOTE", "state_code": "KL"})
    kind, _ = MachineType.objects.get_or_create(makerspace=space, slug="b21", defaults={"name": "Laser"})
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name=f"{tag} laser")
    MachineSession.objects.create(makerspace=space, machine=machine, machine_type=kind, member=user,
                                  source="member_qr", started_at=timezone.now(), started_by=user)
    InventoryWatch.objects.create(makerspace=space, product=make_product(space, name=f"{tag} drill"), user=user)


def test_each_member_gets_their_own_rows_and_nothing_of_the_other(subject_setup):  # noqa: F811
    member, other, space, _foreign, _membership = subject_setup
    _rows_for(member, space, "MINE")
    _rows_for(other, space, "THEIRS")
    files, manifest = files_for(create_subject_export(member, space))
    text = json.dumps(files)
    assert "MINE-BUYER" in text and "MINE-DONOR" in text
    for label in ("shop.ShopOrder", "payments.Donation", "machines.MachineSession", "makerspaces.MembershipRecord",
                  "inventory.InventoryWatch"):
        assert manifest["row_counts"][label] == 1, label
    assert "THEIRS" not in text and other.email not in text and other.username not in text
    assert "SECRET" not in text and "STAFFNOTE" not in text
    assert manifest["left_out"]["records"] and manifest["left_out"]["fields"]


def test_account_deletion_visits_a_space_where_the_person_only_donated(subject_setup):  # noqa: F811
    member, _other, _space, _foreign, _membership = subject_setup
    from apps.makerspaces.models import Makerspace
    elsewhere = Makerspace.objects.create(name="Donated here", slug="b21-donated")
    Donation.objects.create(makerspace=elsewhere, donor=member, donor_name="Me", donor_email=member.email,
                            amount=Decimal(5), currency="usd", access_secret="x", created_by=member)
    assert elsewhere.pk in tenant_ids(member)


def test_a_guardian_a_mentor_and_a_staff_member_each_get_their_own_side(subject_setup):  # noqa: F811
    member, other, space, _foreign, _membership = subject_setup
    child = MinorProfile.objects.create(makerspace=space, user=other, guardian_user=member, guardian_name="GALE-GUARDIAN",
                                        date_of_birth="2015-01-02")
    terms = GuardianConsentTerms.objects.create(makerspace=space, version="1", body="Terms")
    GuardianConsent.objects.create(profile=child, makerspace=space, terms=terms, terms_version="1", method="guardian_account",
                                   signed_name="GALE-SIGNED", guardian_user=member, signed_at=timezone.now(),
                                   valid_until=timezone.now() + timedelta(days=30))
    event = Event.objects.create(makerspace=space, title="Hack day", starts_at=timezone.now(),
                                 ends_at=timezone.now() + timedelta(hours=4), created_by=other)
    role = EventRoleAssignment.objects.create(event=event, makerspace=space, member=member, role="mentor")
    MentorProfile.objects.create(event=event, makerspace=space, assignment=role, skills=["MY-WELDING"], affiliation="MY-LAB")
    NotificationEnvelope.objects.create(
        makerspace=space, recipient=member, feature="bookings", stream="bookings", event="requested", audience="staff",
        message_body="THEIRS-BOOKER asked for the room", source_kind="bookings.booking", source_id="1", dedup_key="b21-r2")
    PlatformPiiAccessGrant.objects.create(actor=other, subject=member, reason="Asked by the member",
                                          expires_at=timezone.now() + timedelta(hours=1))
    files, manifest = files_for(create_subject_export(member, space))
    text = json.dumps(files)
    for own in ("GALE-GUARDIAN", "GALE-SIGNED", "MY-WELDING", "MY-LAB", "Asked by the member", "platform staff"):
        assert own in text, own
    assert manifest["row_counts"]["integrations.NotificationEnvelope"] == 1
    assert "THEIRS-BOOKER" not in text and "2015-01-02" not in text and other.username not in text
    childs, _manifest = files_for(create_subject_export(other, space))
    childs_text = json.dumps(childs)
    assert "2015-01-02" in childs_text and "guardian_recorded" in childs_text
    assert "GALE" not in childs_text and "MY-LAB" not in childs_text
