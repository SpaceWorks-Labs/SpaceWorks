"""backend-B21 F2 (PostgreSQL): one member's export holds their shop, donation, machine and record rows, never another's."""

import json
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.account_deletion_discovery import tenant_ids
from apps.data_export.subject_services import create_subject_export
from apps.inventory.models import InventoryWatch
from apps.machines.models import Machine, MachineSession, MachineType
from apps.makerspaces.models import MakerspaceMembership, MembershipRecord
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
