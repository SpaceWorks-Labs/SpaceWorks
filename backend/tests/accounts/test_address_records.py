"""aud-security-3-r3 F4, decision 2287: records made without signing in follow a confirmed address (PostgreSQL)."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.account_deletion_discovery import tenant_ids
from apps.accounts.address_records import address_counts
from apps.accounts.models import User
from apps.data_export.subject_selectors import subject_query
from apps.integrations.models import EmailLog
from apps.maintenance.models import IssueReport
from apps.makerspaces.models import InvitationRequest
from apps.operations.models import ReportSchedule
from apps.payments.models import Donation, DonationPledge
from apps.shop.models import ShopOrder
from tests.accounts import deletion_factories as f
from tests.return_helpers import make_product
from tests.accounts.test_support_m1d import account, due, m1d_config, proven, purge  # noqa: F401

pytestmark = pytest.mark.django_db


def _gift(space, address, **extra):
    return Donation.objects.create(makerspace=space, donor_name="Private", donor_email=address, amount=Decimal("20"),
                                   currency="INR", status="paid", **extra)


def _records(space, address):
    today = timezone.localdate()
    return {
        "gift": _gift(space, address, donor_note="Private"),
        "receipt": _gift(space, address, wants_tax_receipt=True),
        "pledge": DonationPledge.objects.create(makerspace=space, donor_name="Private", donor_email=address,
                                                amount=Decimal("5"), currency="INR", starts_on=today, next_due_on=today),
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
    assert rows["receipt"].donor_name == "Private"  # the tax receipt needs it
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
    rows, other = _records(space, person.email), _records(elsewhere, person.email)
    _gift(space, "stranger@example.test")
    assert address_counts(person) == {"donations": 4, "pledges": 2, "shop_orders": 2, "issue_reports": 2}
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
    assert address_counts(person)["donations"] == 2 and address_counts(later)["donations"] == 1
    assert set(subject_query(Donation, person, space.pk).values_list("pk", flat=True)) == {rows["gift"].pk, rows["receipt"].pk}
    assert not subject_query(Donation, later, space.pk).exists()
    assert purge(due(person))["purged"] == 1
    _fresh({**rows, "theirs": theirs})
    assert rows["gift"].donor_email == rows["order"].guest_email == rows["report"].reporter_email == rows["form"].email == ""
    assert (theirs.donor_name, theirs.donor_email) == ("Private", old)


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
