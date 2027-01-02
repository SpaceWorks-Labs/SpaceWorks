"""A guest's record goes when the last space that knew the person erased them, and never undoes an own deletion (2387)."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts import account_purge
from apps.accounts.models import User
from apps.makerspaces.models import GuestPass, MembershipErasureRequest
from tests.accounts.account_factories import make_staff
from tests.data_export.test_subject_access import client_for, subject_setup  # noqa: F401
from tests.makerspaces.test_guest_erasure_2363 import _record, guest  # noqa: F401
from tests.makerspaces.test_guest_record_known_elsewhere import _pass_in
from tests.tenant_rls.conftest import probe  # noqa: F401


def _erase_in(guest, space):
    """The desk of ``space`` records and approves; returns the holder as stored."""
    staff = make_staff(space, username=f"guest-erasure-{space.slug}") if space != guest.space else guest.staff
    here = SimpleNamespace(space=space, staff=staff, holder=guest.holder)
    assert _record(here).status_code == 201
    row = MembershipErasureRequest.objects.get(holder=guest.holder, makerspace=space, status="requested")
    answer = client_for(staff).post(reverse("admin-membership-erasure-approve", args=[row.pk]), {}, format="json")
    assert answer.status_code == 200, answer.data
    guest.holder.refresh_from_db()
    return guest.holder


def _drop_pass(row):
    """Passes are evidence: the database refuses a delete outside the purge scope."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.allow_immutable_delete', 'on', true)")
        GuestPass.objects.filter(pk=row.pk).delete()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("order", [("space", "foreign"), ("foreign", "space")])
def test_the_record_goes_when_the_last_space_erased_the_person(probe, guest, order):  # noqa: F811
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    guest.foreign.refresh_from_db()
    _pass_in(guest.foreign, guest.staff, guest.holder)
    first, last = (getattr(guest, name) for name in order)
    assert _erase_in(guest, first).deletion_requested_at is None
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    assert _erase_in(guest, last).deletion_requested_at is not None
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}
    guest.holder.refresh_from_db()
    assert (guest.holder.email, guest.holder.phone, guest.holder.display_name) == ("", "", "Deleted member")


@pytest.mark.django_db(transaction=True)
def test_a_new_pass_in_a_space_that_erased_the_person_counts_again(probe, guest):  # noqa: F811
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    _pass_in(guest.foreign, guest.staff, guest.holder)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    _pass_in(guest.space, guest.staff, guest.holder)
    assert _erase_in(guest, guest.foreign).deletion_requested_at is None


@pytest.mark.django_db(transaction=True)
def test_an_approval_that_failed_changes_nothing_and_can_be_approved_again(probe, guest, monkeypatch):  # noqa: F811
    from django.core.exceptions import FieldError
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    _pass_in(guest.foreign, guest.staff, guest.holder)
    _erase_in(guest, guest.foreign)
    assert _record(guest).status_code == 201
    row = MembershipErasureRequest.objects.get(holder=guest.holder, makerspace=guest.space, status="requested")
    url = reverse("admin-membership-erasure-approve", args=[row.pk])

    def fail(*_args):
        raise FieldError("stands for any fault while the other spaces are asked")

    with monkeypatch.context() as broken, pytest.raises(FieldError):
        broken.setattr("apps.accounts.guest_rows.knows_again", fail)
        client_for(guest.staff).post(url, {}, format="json")
    row.refresh_from_db()
    guest.holder.refresh_from_db()
    assert (row.status, guest.holder.deletion_requested_at) == ("requested", None) and guest.holder.email
    assert GuestPass.objects.get(pk=guest.live.pk).status in GuestPass.LIVE_STATUSES
    answer = client_for(guest.staff).post(url, {}, format="json")
    assert answer.status_code == 200, answer.data
    guest.holder.refresh_from_db()
    assert guest.holder.deletion_requested_at is not None


@pytest.mark.django_db(transaction=True)
def test_an_imported_person_who_deleted_their_account_is_purged(guest):  # noqa: F811
    """As `tenant_migration.portable_people` creates them: a walk-in with the dates of the source."""
    User.objects.filter(pk=guest.holder.pk).update(
        is_active=False, deletion_requested_at=timezone.now() - timedelta(days=40), deletion_purge_after=timezone.now() - timedelta(days=1))
    GuestPass.objects.filter(pk=guest.live.pk).update(status="revoked")
    assert account_purge.purge_deleted_accounts()["purged"] == 1
    guest.holder.refresh_from_db()
    assert guest.holder.account_purged_at and guest.holder.display_name == "Deleted member"


@pytest.mark.django_db(transaction=True)
def test_a_person_with_a_sign_in_never_goes_through_a_guest_erasure(probe, guest):  # noqa: F811
    guest.holder.set_password("a-Long-pass-phrase-42")
    guest.holder.save(update_fields=["password"])
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    guest.holder.refresh_from_db()
    assert guest.holder.is_active and guest.holder.email


@pytest.mark.django_db(transaction=True)
def test_a_third_space_keeps_the_record_until_it_is_gone(probe, guest):  # noqa: F811
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    third = type(guest.foreign).objects.create(name="Third space", slug="guest-third")
    _pass_in(guest.foreign, guest.staff, guest.holder)
    last = _pass_in(third, guest.staff, guest.holder)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    assert _erase_in(guest, guest.foreign).deletion_requested_at is None
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    _drop_pass(last)
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}


@pytest.mark.django_db(transaction=True)
def test_the_refund_of_the_pass_the_approval_ends_keeps_the_record_until_it_is_settled(probe, guest):  # noqa: F811
    from apps.payments.models import Payment, RefundCase
    # A pass never changes its kind (the database refuses it), so a day pass takes the sponsored one's place.
    _drop_pass(guest.live)
    guest.live = GuestPass.objects.create(
        makerspace=guest.space, holder=guest.holder, kind=GuestPass.Kind.DAY, issued_by=guest.staff,
        status=GuestPass.Status.ACTIVE, valid_from=timezone.now(), valid_until=timezone.now() + timedelta(hours=4),
        pass_date=timezone.localdate(), entitlements={})
    Payment.objects.create(
        makerspace=guest.space, member=guest.holder, subject_type=Payment.SubjectType.GUEST_PASS, subject_id=guest.live.pk,
        amount="12.00", currency="usd", created_by=guest.staff)
    Payment.objects.filter(subject_id=guest.live.pk).update(status=Payment.Status.PAID_ONLINE)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    assert RefundCase.objects.filter(status="open").count() == 1
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    # Also when the purge was set first and the case opened afterwards.
    User.objects.filter(pk=guest.holder.pk).update(
        is_active=False, deletion_username="deleted_guest_x", deletion_requested_at=timezone.now(),
        deletion_purge_after=timezone.now())
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    guest.holder.refresh_from_db()
    assert guest.holder.is_active and guest.holder.email
    RefundCase.objects.update(status="declined")
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}


@pytest.mark.django_db(transaction=True)
def test_a_space_that_erased_the_person_as_a_member_does_not_know_them_any_more(probe, guest):  # noqa: F811
    from tests.accounts.account_factories import make_membership
    membership = make_membership(guest.holder, guest.foreign)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    request = MembershipErasureRequest.objects.create(
        makerspace=guest.foreign, membership=membership, status="approved", decided_at=timezone.now())
    assert account_purge.purge_deleted_accounts()["purged"] == 0  # still a member there
    type(membership).objects.filter(pk=membership.pk).update(status="revoked")
    MembershipErasureRequest.objects.filter(pk=request.pk).update(status="rejected")
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    MembershipErasureRequest.objects.filter(pk=request.pk).update(status="approved", decided_at=timezone.now())
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}


def _purge_space(space):
    from apps.makerspaces.lifecycle_purge import purge
    owner = User.objects.filter(username="guest-space-purger").first() or User.objects.create_superuser(
        "guest-space-purger", "guest-space-purger@example.test", "owner-password")
    type(space).objects.filter(pk=space.pk).update(archived_at=timezone.now())
    space.refresh_from_db()
    purge(space, owner)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("order", [("space", "foreign"), ("foreign", "space")])
@pytest.mark.parametrize("third", [False, True])
def test_the_record_goes_when_every_space_is_deleted(guest, order, third):  # noqa: F811
    """The approval goes with its space; what stays with the person says that one was given."""
    _pass_in(guest.foreign, guest.staff, guest.holder)
    if third:
        other = type(guest.foreign).objects.create(name="Third space", slug="guest-third")
        _pass_in(other, make_staff(other, username="guest-third-staff"), guest.holder)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    _purge_space(getattr(guest, order[0]))
    account_purge.purge_deleted_accounts()
    guest.holder.refresh_from_db()
    # The space that never erased them is gone first: only the erased one is left, so the record goes already.
    assert bool(guest.holder.account_purged_at) is (order[0] == "foreign" and not third)
    _purge_space(getattr(guest, order[1]))
    account_purge.purge_deleted_accounts()
    guest.holder.refresh_from_db()
    assert bool(guest.holder.account_purged_at) is not third
    assert bool(guest.holder.email) is third and guest.holder.is_active is third


@pytest.mark.django_db(transaction=True)
def test_a_marked_person_who_signs_in_or_joined_an_organization_stays(guest):  # noqa: F811
    _drop_pass(guest.live)
    guest.holder.set_password("a-Long-pass-phrase-42")
    guest.holder.deletion_username = "erased_guest"
    guest.holder.save(update_fields=["password", "deletion_username"])
    assert account_purge.purge_deleted_accounts() == {"purged": 0, "skipped": 0, "failed": 0}
    guest.holder.set_unusable_password()
    guest.holder.save(update_fields=["password"])
    from apps.organizations.models import Organization, OrganizationMembership
    link = OrganizationMembership.objects.create(
        user=guest.holder, organization=Organization.objects.create(name="Guest org", slug="guest-org"))
    assert account_purge.purge_deleted_accounts() == {"purged": 0, "skipped": 0, "failed": 0}
    link.delete()
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("later", [False, True])
def test_a_row_without_a_time_keeps_nobody_and_a_dated_one_after_the_erasure_does(guest, later):  # noqa: F811
    from apps.presence.models import PresencePreference, PresenceSession
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    _pass_in(guest.foreign, guest.staff, guest.holder)
    assert _erase_in(guest, guest.space).deletion_requested_at is None
    PresencePreference.objects.create(makerspace=guest.space, account=guest.holder)
    if later:
        now = timezone.now()
        PresenceSession.objects.create(makerspace=guest.space, member=guest.holder, account=guest.holder, started_at=now,
                                       ended_at=now, expires_at=now + timedelta(hours=1))
    assert bool(_erase_in(guest, guest.foreign).deletion_requested_at) is not later


@pytest.mark.django_db(transaction=True)
def test_a_walk_in_erased_only_as_a_member_goes_with_the_last_space(guest):  # noqa: F811
    from apps.makerspaces.membership_erasure import approve
    from tests.accounts.account_factories import make_membership
    _drop_pass(guest.live)
    type(guest.foreign).objects.filter(pk=guest.foreign.pk).update(enabled_features=["membership.erasure"])
    other = make_staff(guest.foreign, username="guest-foreign-staff")
    first, last = (MembershipErasureRequest.objects.create(makerspace=space, membership=make_membership(guest.holder, space))
                   for space in (guest.space, guest.foreign))
    approve(guest.staff, first)
    assert account_purge.purge_deleted_accounts()["purged"] == 0
    approve(other, last)
    assert account_purge.purge_deleted_accounts() == {"purged": 1, "skipped": 0, "failed": 0}
