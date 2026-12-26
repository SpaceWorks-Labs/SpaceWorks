"""aud-security-3-r3 F4, decision 2287: records made without signing in follow a confirmed address (PostgreSQL)."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.db import transaction
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.account_deletion_discovery import tenant_ids
from apps.accounts.address_records import address_counts
from apps.accounts.late_returns import clear_late_returns
from apps.accounts.models import User
from apps.backup.space_restore_users import rescrub_deleted_accounts
from apps.data_export.subject_selectors import subject_query
from apps.hardware_requests.models import HardwareRequest
from apps.integrations.models import EmailLog
from apps.maintenance.models import IssueReport
from apps.makerspaces import lifecycle
from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
from apps.makerspaces.models import InvitationRequest
from apps.operations.models import ReportSchedule
from apps.payments.models import Donation, DonationPledge, DonorTaxDetail
from apps.shop.models import ShopOrder
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.accounts import deletion_factories as f
from tests.accounts.account_factories import make_membership
from tests.return_helpers import make_product
from tests.accounts.test_support_m1d import account, due, m1d_config, proven, purge  # noqa: F401

pytestmark = pytest.mark.django_db


def _gift(space, address, **extra):
    """A gift without an account is made by the space's nameless guest, as the service does."""
    maker = extra.get("donor") or get_or_create_anonymous_requester(space)
    return Donation.objects.create(makerspace=space, donor_name="Private", donor_email=address, amount=Decimal("20"),
                                   currency="INR", status="paid", created_by=maker, **extra)


def _records(space, address):
    today = timezone.localdate()
    return {
        "gift": _gift(space, address, donor_note="Private"),
        "receipt": _gift(space, address, wants_tax_receipt=True),
        "pledge": DonationPledge.objects.create(makerspace=space, donor_name="Private", donor_email=address,
                                                amount=Decimal("5"), currency="INR", starts_on=today, next_due_on=today,
                                                created_by=get_or_create_anonymous_requester(space)),
        "order": ShopOrder.objects.create(makerspace=space, guest_name="Private", guest_email=address, total=100,
                                          currency="inr", pickup_code=f"P{space.pk}", pricing_snapshot={"total": "100"}),
        "report": IssueReport.objects.create(makerspace=space, area="inventory", subject_type="inventory_product",
                                             product=make_product(space), source="staff",
                                             title="Broken", description="Loose cable", reporter_name="Private",
                                             reporter_email=address),
        "form": InvitationRequest.objects.create(makerspace=space, name="Private", email=address, phone="1", message="Private"),
        "schedule": ReportSchedule.objects.create(makerspace=space, created_by=f.identity(), report_key="summary",
                                                  next_run_at=timezone.now() + timedelta(days=1),
                                                  recipient_emails=[address, "board@example.test"]),
    }


def _fresh(rows):
    for row in rows.values():
        row.refresh_from_db()
    return rows


def test_a_confirmed_address_clears_the_records_of_a_space_with_no_other_tie():
    person, space = account(), f.space()
    rows, address = _records(space, person.email.upper()), person.email
    assert tenant_ids(person) == {space.pk}
    assert purge(due(person))["purged"] == 1
    _fresh(rows)
    assert (rows["gift"].donor_name, rows["gift"].donor_email, rows["gift"].donor_note) == ("", "", "")
    assert (rows["gift"].amount, rows["gift"].status) == (Decimal("20"), "paid")
    assert (rows["receipt"].donor_name, rows["receipt"].donor_email) == ("Private", "")  # the tax receipt needs the name
    assert rows["pledge"].status == "cancelled" and rows["pledge"].donor_email == ""
    assert (rows["order"].guest_name, rows["order"].guest_email, rows["order"].total) == ("", "", 100)
    assert (rows["report"].reporter_name, rows["report"].reporter_email) == ("", "")
    assert rows["report"].description == "Loose cable"
    assert rows["form"].name == rows["form"].email == rows["form"].message == ""
    assert rows["schedule"].recipient_emails == ["board@example.test"] and address not in rows["schedule"].recipient_emails


def test_an_unconfirmed_address_clears_nothing():
    """Staff typed it; the records may be another person's."""
    person, space = account(verified=False), f.space()
    rows, address = _records(space, person.email), person.email
    assert space.pk not in tenant_ids(person)
    f.request(person, space)  # another tie, so the purge does visit the space
    assert purge(due(person))["purged"] == 1
    _fresh(rows)
    assert rows["gift"].donor_email == rows["order"].guest_email == rows["report"].reporter_email == address
    assert rows["form"].email == address and rows["pledge"].status == "active"
    assert address in rows["schedule"].recipient_emails


def test_a_record_that_names_another_account_stays():
    person, other, space = account(), account(), f.space()
    theirs = _gift(space, person.email, donor=other)
    mine = _gift(space, person.email)
    assert purge(due(person))["purged"] == 1
    _fresh({"a": theirs, "b": mine})
    assert (theirs.donor_name, mine.donor_name) == ("Private", "")


def test_the_preview_and_the_data_export_cover_the_same_records():
    person, space, elsewhere = account(), f.space(), f.space()
    make_membership(person, space)  # the export is per space and for its members
    rows, other = _records(space, person.email), _records(elsewhere, person.email)
    _gift(space, "stranger@example.test")
    counts = {kind: count for kind, count in address_counts(person).items() if count}
    assert counts == {"donations": 4, "pledges": 2, "shop_orders": 2, "issue_reports": 2}
    assert account_deletion.preview(proven(person))["guest_records"] == address_counts(person)
    for model, keys in ((Donation, ("gift", "receipt")), (DonationPledge, ("pledge",)), (ShopOrder, ("order",)),
                        (IssueReport, ("report",))):
        found = set(subject_query(model, person, space.pk).values_list("pk", flat=True))
        assert found == {rows[key].pk for key in keys} and not found & {other[key].pk for key in keys}
    User.objects.filter(pk=person.pk).update(email_verified_at=None)
    person.refresh_from_db()
    assert not subject_query(Donation, person, space.pk).exists()


def test_records_under_an_earlier_confirmed_address_go_and_a_later_holders_stay():
    person, space, elsewhere = account(), f.space(), f.space()
    old = person.email
    rows = _records(space, old)
    f.moved_in_control(person, "moved@example.test")
    later = account()  # the next owner of the mailbox
    User.objects.filter(pk=later.pk).update(email=old)
    later.refresh_from_db()
    theirs = _gift(elsewhere, old)
    assert tenant_ids(person) == {space.pk}
    make_membership(person, space)
    make_membership(later, space)  # may ask for an export here, and still does not get the earlier holder's rows
    assert address_counts(person)["donations"] == 2 and address_counts(later)["donations"] == 1
    assert set(subject_query(Donation, person, space.pk).values_list("pk", flat=True)) == {rows["gift"].pk, rows["receipt"].pk}
    assert not subject_query(Donation, later, space.pk).exists()
    assert purge(due(person))["purged"] == 1
    _fresh({**rows, "theirs": theirs})
    assert rows["gift"].donor_email == rows["order"].guest_email == rows["report"].reporter_email == rows["form"].email == ""
    assert (theirs.donor_name, theirs.donor_email) == ("Private", old)


@pytest.mark.django_db(transaction=True)  # the PAN needs a tenant key, made outside a transaction
def test_an_erased_persons_receipt_and_restored_rows_never_reach_the_next_holder(settings):
    """aud-security-3-r4 F1."""
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    person, space = account(), f.space()
    address = person.email
    detail = DonorTaxDetail.objects.create(makerspace=space, pan="FGHIJ5678K", address="42 Maker Street")
    receipt = _gift(space, address, wants_tax_receipt=True, tax_detail=detail)
    assert purge(due(person))["purged"] == 1
    receipt.refresh_from_db()
    assert (receipt.donor_name, receipt.donor_email) == ("Private", "")
    back = _gift(space, address)  # a restore of the space brings an old row back
    Donation.objects.filter(pk=back.pk).update(created_at=timezone.now() - timedelta(days=30))
    later = account()
    User.objects.filter(pk=later.pk).update(email=address)
    later.refresh_from_db()
    make_membership(later, space)
    assert not any(address_counts(later).values())
    assert not subject_query(Donation, later, space.pk).exists() and not subject_query(DonorTaxDetail, later, space.pk).exists()
    theirs = _gift(space, address)
    with transaction.atomic():  # as the restore calls it: inside its own transaction
        assert rescrub_deleted_accounts(space, set()) == 1  # nothing but the address leads to the erased account
    _fresh({"back": back, "theirs": theirs})
    assert (back.donor_name, back.donor_email, theirs.donor_name) == ("", "", "Private")
    assert set(subject_query(Donation, later, space.pk).values_list("pk", flat=True)) == {theirs.pk}


def _guest_rows(space, address, *, loan="returned"):
    """What a person can leave behind without an account since decision 2334."""
    own = {"member": None, "name": "Private", "email": address, "phone": "1"}
    place, room = f.registration(None, space), f.booking(None, space)
    for row in (place, room):
        for column, value in own.items():
            setattr(row, column, value)
        row.save()
    nameless = get_or_create_anonymous_requester(space)
    job = f.service_job(None, space, status="collected", legacy=True, requester=nameless)
    borrowed = f.request(nameless, space, status=loan)
    job.requester_name, job.contact_email, job.description = "Private", address, "Private"
    borrowed.requester_name, borrowed.requester_contact_email = "Private", address
    borrowed.anonymous_payload_fingerprint = "made-of-the-address"
    job.save()
    borrowed.save()
    return {"place": place, "room": room, "job": job, "loan": borrowed}


def test_places_bookings_jobs_and_loans_made_without_signing_in_go_too():
    """Decision 2334."""
    person, space = account(), f.space()
    rows, strangers = _guest_rows(space, person.email.upper()), _guest_rows(space, "stranger@example.test")
    counts = address_counts(person)
    assert {counts[kind] for kind in ("registrations", "bookings", "machine_jobs", "hardware_requests")} == {1}
    assert tenant_ids(person) == {space.pk}
    assert purge(due(person))["purged"] == 1
    _fresh(rows)
    _fresh(strangers)
    assert (rows["place"].name, rows["place"].phone, rows["room"].name) == ("Deleted member", "", "Deleted member")
    assert rows["place"].email.startswith("deleted+") and rows["room"].email.startswith("deleted+")
    assert (rows["job"].requester_name, rows["job"].contact_email, rows["job"].description) == ("", "", "")
    assert (rows["loan"].requester_name, rows["loan"].requester_contact_email) == ("Deleted member", "")
    assert rows["loan"].anonymous_payload_fingerprint == "" and rows["loan"].status == "returned"
    assert strangers["place"].name == strangers["room"].name == strangers["loan"].requester_name == "Private"
    assert strangers["job"].contact_email == "stranger@example.test"


def test_a_loan_still_out_blocks_the_deletion_also_without_an_account():
    person, space = account(), f.space()
    _guest_rows(space, person.email, loan="issued")
    blockers = account_deletion.preview(proven(person))["blockers"]
    assert [(row["code"], row["makerspace_id"], row["count"]) for row in blockers] == [
        ("active_loans_without_account", space.pk, 1)]


def test_a_loan_whose_address_nobody_proved_blocks_nothing():
    """Decision 2350: the retired form took an address without a mail code."""
    person, space = account(), f.space()
    loan = _guest_rows(space, person.email, loan="issued")["loan"]
    HardwareRequest.objects.filter(pk=loan.pk).update(requester_contact_verified=False)
    assert account_deletion.preview(proven(person))["blockers"] == []


def test_the_operator_ends_the_block_in_an_archived_and_in_a_moved_space():
    """Decision 2350, docs/privacy-account-deletion.md: both ways, with the services the console calls."""
    root = User.objects.create_superuser(username="closed-space-operator")
    person, old, moved = account(), f.space(), f.space()
    loan = _guest_rows(old, person.email, loan="issued")["loan"]
    _guest_rows(moved, person.email, loan="issued")
    lifecycle.archive(old, root)
    lifecycle.archive(moved, root)
    now = timezone.now()
    SourceMigrationGate.objects.create(makerspace=moved, state="migrated_out", owner_id=uuid4(), heartbeat_at=now,
                                       lease_expires_at=now)
    blockers = account_deletion.preview(proven(person))["blockers"]
    assert [(row["code"], row["makerspace_id"], row["makerspace_closed"]) for row in blockers] == [
        ("active_loans_without_account", old.pk, True), ("makerspace_gated", moved.pk, True)]
    lifecycle.purge(moved, root)
    old.refresh_from_db()
    old = lifecycle.unarchive(old, root)
    HardwareRequest.objects.filter(pk=loan.pk).update(status="returned")  # what a recorded return leaves
    lifecycle.archive(old, root)
    assert account_deletion.preview(proven(person))["blockers"] == []


def test_a_walk_in_with_the_same_typed_address_keeps_nothing_from_being_erased():
    """unit-scope-2-r3 F4: staff typed the owner's address on a walk-in; that proves nothing."""
    person, space = account(), f.space()
    walk_in = account(verified=False)
    User.objects.filter(pk=walk_in.pk).update(is_walk_in=True, email=person.email)
    log = EmailLog.objects.create(makerspace=space, to_email=person.email, subject="Private")
    platform = EmailLog.objects.create(to_email=person.email, subject="Private")
    to_walk_in = EmailLog.objects.create(makerspace=space, recipient=walk_in, to_email=person.email, subject="Theirs")
    assert tenant_ids(person) == {space.pk}
    assert purge(due(person))["purged"] == 1
    _fresh({"log": log, "platform": platform, "to_walk_in": to_walk_in})
    assert log.to_email == log.subject == platform.to_email == platform.subject == ""
    assert to_walk_in.subject == "Theirs"


def test_an_unconfirmed_accounts_deletion_leaves_mails_that_name_no_account():
    person, space = account(verified=False), f.space()
    log = EmailLog.objects.create(makerspace=space, to_email=person.email, subject="Another person's")
    f.request(person, space)
    assert purge(due(person))["purged"] == 1
    _fresh({"log": log})
    assert log.subject == "Another person's"


def test_the_contact_of_a_loan_returned_after_the_erasure_goes_with_the_next_daily_run():
    """aud-security-3-r5 F2."""
    person, moved, space = account(), account(), f.space()
    address, left = person.email, moved.email
    loan = _guest_rows(space, address, loan="issued")["loan"]
    f.moved_in_control(moved, "elsewhere@example.test")  # only changed address: nothing of theirs is cleared
    kept = f.request(get_or_create_anonymous_requester(space), space, status="returned")
    HardwareRequest.objects.filter(pk=kept.pk).update(created_at=timezone.now() - timedelta(days=1))
    kept.refresh_from_db()
    kept.requester_contact_email = left
    kept.save()
    assert purge(due(person))["purged"] == 1
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    clear_late_returns(counts)
    loan.refresh_from_db()
    assert loan.requester_contact_email == address and loan.requester_name == "Private"
    HardwareRequest.objects.filter(pk=loan.pk).update(status="returned")
    later = account()
    User.objects.filter(pk=later.pk).update(email=address)
    theirs = f.request(get_or_create_anonymous_requester(space), space, status="returned")
    theirs.requester_contact_email = address
    theirs.save()
    clear_late_returns(counts)
    clear_late_returns(counts)
    for row in (loan, theirs, kept):
        row.refresh_from_db()
    assert (loan.requester_contact_email, loan.requester_name, loan.anonymous_payload_fingerprint) == ("", "Deleted member", "")
    assert (theirs.requester_contact_email, kept.requester_contact_email) == (address, left)
    assert counts == {"purged": 0, "skipped": 0, "failed": 0}
