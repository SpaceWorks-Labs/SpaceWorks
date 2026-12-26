"""A guest's record stays while any other space knows the person, whatever the asking request can see (decision 2363)."""
import importlib
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db.migrations.exceptions import IrreversibleError
from django.utils import timezone

from apps.accounts import account_deletion_discovery as discovery
from apps.accounts import account_purge, guest_record
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import account_profile_purge, guest_erasure
from apps.makerspaces.models import GuestPass, MembershipErasureRequest
from apps.tenant_rls.context import bind, capability_context, current, tenant_context
from tests.makerspaces.test_guest_erasure_2363 import _approve, _record, guest  # noqa: F401
from tests.data_export.test_subject_access import subject_setup  # noqa: F401
from tests.tenant_rls.conftest import probe  # noqa: F401

NOW = timezone.now()


def _holder(**changes):
    values = {"pk": 8, "account_kind": "member", "is_walk_in": True, "email_verified_at": None, "is_active": False,
              "deletion_requested_at": NOW, "deletion_purge_after": NOW, "purge_started_at": None,
              "account_purged_at": None, "deletion_username": "deleted_x", "has_usable_password": lambda: False,
              "saved": [], **changes}
    holder = SimpleNamespace(**values)
    holder.save = lambda update_fields: holder.saved.extend(update_fields)
    return holder


@pytest.fixture
def rows(monkeypatch):
    """Spaces 4 and 5 hold rows of the person. As with row security, a scope shows only its own rows."""
    known = SimpleNamespace(spaces={4, 5}, approved={4}, decided=NOW, organizations=set(), restored=[], progress=[])

    def seen(_user):
        binding = current()
        return known.spaces if binding is None or binding.capability else known.spaces & binding.scope

    monkeypatch.setattr(discovery, "alias_tenant_ids", seen)
    monkeypatch.setattr(discovery, "organization_ids", lambda _user: known.organizations)
    monkeypatch.setattr(guest_record.SocialIdentity, "objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(exists=lambda: False)))
    monkeypatch.setattr(guest_record, "_deciding_spaces", lambda user: (
        known.approved if user.deletion_requested_at == known.decided else set()))
    monkeypatch.setattr(guest_record.audit, "record", lambda *_a, **kw: known.restored.append(kw["meta"]))
    monkeypatch.setattr("apps.accounts.models_account_purge.AccountPurgeProgress.objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(delete=lambda: known.progress.append("deleted"))))
    return known


@pytest.mark.parametrize("scope", [
    lambda: tenant_context(4), lambda: bind(None), lambda: capability_context("platform_console")])
def test_the_question_sees_every_space_from_inside_one(rows, scope):
    holder = _holder(deletion_requested_at=None)
    with scope():
        outer = current()
        assert guest_erasure._only_known_here(holder, 4) is False
        rows.spaces = {4}
        assert guest_erasure._only_known_here(holder, 4) is True
        assert current() is outer


def test_an_answer_over_some_spaces_only_never_counts(rows, monkeypatch):
    monkeypatch.setattr("apps.events.profile_photos.purge_scope.purge_dependency_scope", nullcontext)
    rows.spaces = {4}
    with tenant_context(4):
        assert guest_record.only_known_to(_holder(), {4}) is False


def test_a_space_that_got_to_know_the_person_since_calls_the_purge_off(rows):
    holder = _holder(purge_started_at=NOW)
    assert guest_record.keep_if_known(holder) is True
    assert holder.is_active and holder.deletion_username == ""
    assert (holder.deletion_requested_at, holder.deletion_purge_after, holder.purge_started_at) == (None, None, None)
    assert {"is_active", "deletion_requested_at", "deletion_purge_after", "purge_started_at"} <= set(holder.saved)
    assert rows.restored == [{"method": "known_elsewhere"}] and rows.progress == ["deleted"]


@pytest.mark.parametrize("change, kept", [
    ({"spaces": {4}}, False), ({"spaces": set(), "approved": set()}, False),  # the approving space itself is gone
    ({"spaces": {4}, "organizations": {2}}, True),
    ({"spaces": {4}, "approved": set()}, True)])
def test_the_purge_goes_on_only_when_nobody_else_knows_the_person(rows, change, kept):
    vars(rows).update(change)
    assert guest_record.keep_if_known(_holder()) is kept


def test_a_record_that_became_an_account_is_kept_and_an_own_deletion_goes_on(rows):
    rows.spaces = {4}
    assert guest_record.keep_if_known(_holder(is_walk_in=False)) is True
    assert guest_record.keep_if_known(_holder(is_walk_in=False, deletion_requested_at=NOW - timedelta(days=9))) is False


def test_the_purge_asks_under_the_lock_and_scrubs_nothing_when_the_record_is_kept(monkeypatch):
    asked, holder = [], _holder()
    monkeypatch.setattr(account_purge.transaction, "atomic", nullcontext)
    monkeypatch.setattr(account_purge, "User", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda **kw: asked.append(kw) or SimpleNamespace(get=lambda **_kw: holder))))
    monkeypatch.setattr(account_purge, "keep_if_known", lambda user: asked.append(user) or True)
    monkeypatch.setattr(account_purge, "alias_tenant_ids", lambda _user: pytest.fail("the purge went on"))
    account_purge.purge_account.__wrapped__(8, {})
    assert asked == [{}, holder]  # a full lock, not `no_key`, or another space could still add a row


def test_nothing_ends_while_the_question_cannot_be_answered(monkeypatch):
    def fails():
        raise RuntimeError("no answer")
    monkeypatch.setattr("apps.accounts.apple_revocation.sweep_revocations", lambda: None)
    monkeypatch.setattr(account_purge, "keep_known_guests", fails)
    monkeypatch.setattr(account_purge, "end_for_deleted_accounts", lambda _counts: pytest.fail("ended"))
    monkeypatch.setattr(account_purge, "clear_late_returns", lambda _counts: None)
    monkeypatch.setattr(account_purge, "User", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(values_list=lambda *_a, **_k: SimpleNamespace(iterator=lambda: ())))))
    assert account_purge.purge_deleted_accounts()["failed"] == 1


def test_a_file_another_space_still_names_is_not_released(monkeypatch):
    released = []

    def named(*_args, **_kw):
        binding = current()
        return ["a.png"] if binding is None or binding.capability else []
    monkeypatch.setattr(account_profile_purge, "without_account_held", list)
    rows = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(values_list=named))
    monkeypatch.setattr(account_profile_purge.MemberProfile, "objects", rows)
    monkeypatch.setattr(account_profile_purge.MemberProject, "objects", rows)
    monkeypatch.setattr("apps.makerspaces.profile_images._release", released.append)
    with tenant_context(4):
        account_profile_purge.release_unnamed(["a.png", "b.png"])
    assert released == ["b.png"]


@pytest.mark.parametrize("count", [0, 2])
def test_undoing_the_migration_never_drops_a_guest_request(count):
    module = importlib.import_module("apps.makerspaces.migrations.0180_guest_erasure_requests")
    rows = SimpleNamespace(filter=lambda **kw: SimpleNamespace(count=lambda: count if kw == {"holder__isnull": False} else 9))
    registry = SimpleNamespace(get_model=lambda *_a: SimpleNamespace(objects=SimpleNamespace(using=lambda _alias: rows)))
    editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))
    last = module.Migration.operations[-1]  # a reverse runs it first
    assert last.reversible and last.reverse_code is module.keep_guest_requests
    if count:
        with pytest.raises(IrreversibleError, match="2 data erasure"):
            last.reverse_code(registry, editor)
    else:
        last.reverse_code(registry, editor)


# --- With PostgreSQL and a role that row security holds ----------------------------------------------------------

def _pass_in(space, issuer, holder):
    return GuestPass.objects.create(
        makerspace=space, holder=holder, kind=GuestPass.Kind.SPONSORED, issued_by=issuer, status=GuestPass.Status.ACTIVE,
        valid_from=timezone.now(), valid_until=timezone.now() + timedelta(hours=4), entitlements={})


@pytest.mark.django_db(transaction=True)
def test_a_pass_in_another_space_keeps_the_record_under_row_security(probe, guest):  # noqa: F811
    other = _pass_in(guest.foreign, guest.staff, guest.holder)
    with tenant_context(guest.space.pk):
        assert not GuestPass.objects.filter(pk=other.pk).exists()  # or the test proves nothing
        assert discovery.alias_tenant_ids(guest.holder) == {guest.space.pk}
    assert _record(guest).status_code == 201 and _approve(guest).status_code == 200
    guest.holder.refresh_from_db()
    other.refresh_from_db()
    assert guest.holder.is_active and guest.holder.deletion_requested_at is None and guest.holder.email
    assert other.status == "active"
    assert AuditLog.objects.get(action="membership.erasure_approved").meta["record_removed"] is False
    assert account_purge.purge_deleted_accounts()["purged"] == 0


@pytest.mark.django_db(transaction=True)
def test_a_pass_given_after_the_approval_calls_the_purge_off(probe, guest):  # noqa: F811
    assert _record(guest).status_code == 201 and _approve(guest).status_code == 200
    guest.holder.refresh_from_db()
    assert guest.holder.deletion_requested_at is not None
    other = _pass_in(guest.foreign, guest.staff, guest.holder)
    assert account_purge.purge_deleted_accounts() == {"purged": 0, "skipped": 0, "failed": 0}
    guest.holder.refresh_from_db()
    other.refresh_from_db()
    assert guest.holder.is_active and guest.holder.email and guest.holder.deletion_requested_at is None
    assert other.status == "active"
    assert MembershipErasureRequest.objects.get().status == "approved"
    assert User.objects.filter(pk=guest.holder.pk, account_purged_at__isnull=True).exists()
