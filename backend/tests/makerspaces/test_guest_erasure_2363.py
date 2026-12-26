"""Decision 2363: a walk-in who only holds a guest pass can be erased by the same request, scrub and purge."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import guest_erasure, membership_erasure
from apps.makerspaces.models import GuestPass, Makerspace, MembershipErasureRequest
from tests.accounts.account_factories import make_membership, make_staff
from tests.data_export.test_subject_access import client_for, subject_setup  # noqa: F401

REASON = "Asked at the desk on 3 March 2026"


def test_the_request_names_the_member_or_the_pass_holder():
    guest, member = User(pk=8), User(pk=9)
    assert MembershipErasureRequest(holder=guest).person is guest
    row = MembershipErasureRequest(membership_id=4)
    row._state.fields_cache["membership"] = SimpleNamespace(user=member)
    assert row.person is member


def test_a_guest_request_never_reaches_the_member_path(monkeypatch):
    monkeypatch.setattr(guest_erasure, "approve_guest", lambda actor, row, note: ("guest", note))
    monkeypatch.setattr(membership_erasure.transaction, "atomic", lambda: pytest.fail("the member path ran"))
    assert membership_erasure.approve("staff", MembershipErasureRequest(holder=User(pk=8)), "ok") == ("guest", "ok")


@pytest.mark.parametrize("change, gone", [
    ({}, True), ({"is_walk_in": False}, False), ({"signs_in": True}, False), ({"spaces": {4, 5}}, False),
    ({"organizations": {2}}, False), ({"social": True}, False), ({"email_verified_at": "yesterday"}, False),
])
def test_the_record_goes_only_when_nothing_else_refers_to_it(monkeypatch, change, gone):
    facts = {"is_walk_in": True, "signs_in": False, "spaces": {4}, "organizations": set(), "social": False,
             "email_verified_at": None, **change}
    holder = SimpleNamespace(pk=8, account_kind="member", deletion_requested_at=None, is_walk_in=facts["is_walk_in"],
                             email_verified_at=facts["email_verified_at"], has_usable_password=lambda: facts["signs_in"])
    monkeypatch.setattr("apps.accounts.account_deletion_discovery.alias_tenant_ids", lambda _: facts["spaces"])
    monkeypatch.setattr("apps.accounts.account_deletion_discovery.organization_ids", lambda _: facts["organizations"])
    monkeypatch.setattr("apps.accounts.guest_record._erased_at", lambda _: {})
    monkeypatch.setattr("apps.accounts.guest_record._open_business", lambda _: False)
    monkeypatch.setattr("apps.accounts.guest_record.SocialIdentity.objects", SimpleNamespace(
        filter=lambda **_: SimpleNamespace(exists=lambda: facts["social"])))
    assert guest_erasure._only_known_here(holder, 4) is gone


# --- With a database ---------------------------------------------------------------------------------------------

@pytest.fixture
def guest(subject_setup):  # noqa: F811
    _member, _other, space, foreign, _membership = subject_setup
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=["membership.erasure"])
    from datetime import timedelta

    from django.utils import timezone
    staff, now = make_staff(space, username="guest-erasure-staff"), timezone.now()
    holder = User.objects.create(username="walkin_guest_2363", display_name="Guest Ada", email="ada-2363@example.test",
                                 phone="0151 234567", is_walk_in=True)
    holder.set_unusable_password()
    holder.save(update_fields=["password"])
    live = GuestPass.objects.create(makerspace=space, holder=holder, kind=GuestPass.Kind.SPONSORED, issued_by=staff,
                                    status=GuestPass.Status.ACTIVE, valid_from=now, valid_until=now + timedelta(hours=4),
                                    pass_date=now.date(), entitlements={})
    return SimpleNamespace(space=space, foreign=foreign, staff=staff, holder=holder, live=live)


def _record(guest):
    return client_for(guest.staff).post(reverse("admin-member-erasure-record", args=[guest.space.pk, guest.holder.pk]),
                                        {"reason": REASON}, format="json")


def _approve(guest):
    row = MembershipErasureRequest.objects.get(holder=guest.holder)
    return client_for(guest.staff).post(reverse("admin-membership-erasure-approve", args=[row.pk]), {}, format="json")


@pytest.mark.django_db(transaction=True)
def test_a_guest_is_recorded_listed_and_erased(guest):
    assert _record(guest).status_code == 201
    assert _record(guest).status_code == 400  # one open request for one person
    queue = client_for(guest.staff).get(reverse("admin-membership-erasure-requests", args=[guest.space.pk])).json()["results"]
    assert [(row["membership"], row["member_name"], row["blockers"]) for row in queue] == [(None, "Guest Ada", [])]
    answer = _approve(guest)
    assert answer.status_code == 200, answer.data
    guest.live.refresh_from_db()
    guest.holder.refresh_from_db()
    assert guest.live.status == "revoked"
    assert guest.holder.deletion_requested_at and not guest.holder.is_active
    entry = AuditLog.objects.get(action="membership.erasure_approved")
    assert entry.meta["record_removed"] is True and "membership_id" not in entry.meta
    from apps.accounts.account_purge import purge_deleted_accounts
    assert purge_deleted_accounts()["purged"] == 1
    guest.holder.refresh_from_db()
    assert (guest.holder.email, guest.holder.phone, guest.holder.display_name) == ("", "", "Deleted member")


@pytest.mark.django_db(transaction=True)
def test_a_guest_known_to_another_space_keeps_the_record(guest):
    make_membership(guest.holder, guest.foreign)
    assert _record(guest).status_code == 201 and _approve(guest).status_code == 200
    guest.holder.refresh_from_db()
    assert guest.holder.is_active and guest.holder.deletion_requested_at is None and guest.holder.email


@pytest.mark.django_db(transaction=True)
def test_a_guest_who_became_a_member_is_not_erased_as_a_guest(guest):
    assert _record(guest).status_code == 201
    make_membership(guest.holder, guest.space)
    refused = _approve(guest)
    assert refused.status_code == 400 and "became_member" in str(refused.data["code"])
    assert MembershipErasureRequest.objects.get().status == "requested"


def test_a_second_open_request_is_refused_in_plain_words(monkeypatch):
    from django.db import IntegrityError
    monkeypatch.setattr(guest_erasure.transaction, "atomic", nullcontext)
    monkeypatch.setattr(membership_erasure, "_lock", lambda pk: SimpleNamespace(pk=pk))

    def taken(**_values):
        raise IntegrityError("uniq_guest_open_erasure")
    monkeypatch.setattr(guest_erasure, "MembershipErasureRequest", SimpleNamespace(objects=SimpleNamespace(create=taken)))
    with pytest.raises(ValidationError):
        guest_erasure.record_guest_erasure("staff", SimpleNamespace(pk=4), User(pk=8), REASON)


def test_a_member_erasure_puts_a_walk_in_on_the_list_of_the_daily_purge(monkeypatch):
    marked, holder = [], SimpleNamespace(is_walk_in=True, deletion_requested_at=None, deletion_username="", is_active=True)
    holder.save = lambda update_fields: marked.append(update_fields)
    row = SimpleNamespace(pk=1, membership_id=2, membership=SimpleNamespace(user_id=8, status="revoked", pk=2), makerspace_id=4,
                          Status=MembershipErasureRequest.Status, save=lambda: None)
    locked = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda pk: marked.append(pk) or holder))
    monkeypatch.setattr(membership_erasure.transaction, "atomic", nullcontext)
    for name, answer in {"_lock": SimpleNamespace(pk=4), "_open": row, "blockers_for": {}, "anonymise": None, "_tell": None}.items():
        monkeypatch.setattr(membership_erasure, name, lambda *_a, answer=answer: answer)
    monkeypatch.setattr(membership_erasure, "MakerspaceMembership", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(get=lambda pk: row.membership))))
    monkeypatch.setattr("apps.accounts.repeating_ends.end_pledges", lambda *_a, **_kw: None)
    monkeypatch.setattr(membership_erasure.audit, "record", lambda *_a, **_kw: None)
    monkeypatch.setattr("apps.accounts.models.User.objects", locked)
    membership_erasure.approve("staff", row)
    assert marked == [8, ["deletion_username"]] and holder.deletion_username == "erased_guest" and holder.is_active
