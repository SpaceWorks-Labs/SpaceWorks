"""A guest's record stays while any other space knows the person, whatever the asking request can see (decision 2363)."""
import importlib
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db.migrations.exceptions import IrreversibleError
from django.utils import timezone

from apps.accounts import account_deletion_discovery as discovery
from apps.accounts import account_purge, guest_record, guest_rows, repeating_ends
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
              "account_purged_at": None, "deletion_username": "deleted_guest_x", "has_usable_password": lambda: False,
              "saved": [], **changes}
    holder = SimpleNamespace(**values)
    holder.save = lambda update_fields: holder.saved.extend(update_fields)
    return holder


@pytest.fixture
def rows(monkeypatch):
    """Spaces 4 and 5 hold rows of the person. As with row security, a scope shows only its own rows."""
    known = SimpleNamespace(spaces={4, 5}, approved={4}, decided=NOW, organizations=set(), erased={}, again=set(), owed=False,
                            restored=[], progress=[])

    def seen(_user):
        binding = current()
        return known.spaces if binding is None or binding.capability else known.spaces & binding.scope

    monkeypatch.setattr(discovery, "alias_tenant_ids", seen)
    monkeypatch.setattr(discovery, "organization_ids", lambda _user: known.organizations)
    monkeypatch.setattr(guest_record.SocialIdentity, "objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(exists=lambda: False)))
    monkeypatch.setattr(guest_record, "_deciding_spaces", lambda user: (
        known.approved if user.deletion_requested_at == known.decided else set()))
    monkeypatch.setattr(guest_record, "_open_business", lambda _user: known.owed)
    monkeypatch.setattr(guest_record, "_erased_at", lambda _user: known.erased)
    monkeypatch.setattr(guest_rows, "knows_again", lambda _user, space, _when: space in known.again)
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
    assert holder.is_active and holder.deletion_username == guest_record.KEPT_MARK
    assert (holder.deletion_requested_at, holder.deletion_purge_after, holder.purge_started_at) == (None, None, None)
    assert {"is_active", "deletion_requested_at", "deletion_purge_after", "purge_started_at"} <= set(holder.saved)
    assert rows.restored == [{"method": "known_elsewhere"}] and rows.progress == ["deleted"]


@pytest.mark.parametrize("change, kept", [
    ({"spaces": {4}}, False), ({"spaces": set(), "approved": set()}, False),  # the approving space itself is gone
    ({"spaces": {4}, "organizations": {2}}, True), ({"spaces": {4}, "owed": True}, True),  # a refund of the space itself
    ({"spaces": {4}, "approved": set()}, True)])
def test_the_purge_goes_on_only_when_nobody_else_knows_the_person(rows, change, kept):
    vars(rows).update(change)
    assert guest_record.keep_if_known(_holder()) is kept


@pytest.mark.parametrize("walk_in", [True, False])
def test_an_own_deletion_is_carried_out_also_when_it_was_imported(rows, walk_in):
    """An import creates everybody as a walk-in, with the deletion dates and without the mark."""
    for own in (NOW, NOW - timedelta(days=9)):
        rows.decided = None
        holder = _holder(is_walk_in=walk_in, deletion_username="", deletion_requested_at=own)
        assert guest_record.keep_if_known(holder) is False and holder.saved == []
    assert guest_record.keep_if_known(_holder(is_walk_in=walk_in, deletion_username="deleted_x")) is False


def test_the_mark_outlives_the_approving_space_and_the_record_that_became_an_account(rows):
    rows.approved, rows.spaces = set(), {5}
    assert guest_record.keep_if_known(_holder()) is True
    rows.spaces = set()
    assert guest_record.keep_if_known(_holder()) is False
    assert guest_record.keep_if_known(_holder(is_walk_in=False)) is True


@pytest.mark.parametrize("active", [True, False])
def test_a_purge_that_is_called_off_gives_back_the_state_from_before(rows, active):
    holder = _holder(is_active=active, deletion_requested_at=None)
    guest_record.set_purge(holder, NOW)
    assert not holder.is_active and holder.deletion_requested_at == holder.deletion_purge_after == NOW
    assert guest_record.keep_if_known(holder) is True and holder.is_active is active


@pytest.mark.parametrize("change, gone", [
    ({"erased": {5: NOW}}, True),  # A let go before B decides, or B before A
    ({"erased": {5: NOW}, "again": {5}}, False), ({"spaces": {4, 5, 6}, "erased": {5: NOW}}, False),
    ({"spaces": {4, 5, 6}, "erased": {5: NOW, 6: NOW}}, True), ({"erased": {5: NOW}, "organizations": {2}}, False)])
def test_a_space_that_erased_the_person_does_not_know_them_any_more(rows, change, gone):
    vars(rows).update(change)
    assert guest_record.only_known_to(_holder(), {4}) is gone
    assert guest_record.only_known_to(_holder(has_usable_password=lambda: True), {4}) is False


def test_the_mark_of_a_kept_guest_starts_no_deletion_and_writes_over_none(rows):
    holder = _holder(deletion_requested_at=None, deletion_username="", is_active=True)
    guest_record.mark_kept(holder)
    assert holder.deletion_username == guest_record.KEPT_MARK and holder.saved == ["deletion_username"] and holder.is_active
    rows.approved, rows.spaces = set(), set()
    for own in (_holder(deletion_username="deleted_x"), _holder(is_walk_in=False, deletion_requested_at=None)):
        guest_record.mark_kept(own)
        assert own.saved == [] and guest_record.KEPT_MARK != own.deletion_username
    # Were the mark ever left beside a person's own deletion, that deletion still goes on.
    assert guest_record.keep_if_known(_holder(deletion_username=guest_record.KEPT_MARK)) is False


def test_the_last_other_space_that_lets_go_ends_the_record(rows):
    rows.erased = {4: NOW}
    holder = _holder(deletion_requested_at=None, is_active=True)
    guest_record._let_go(holder)
    assert holder.deletion_requested_at is None and holder.saved == []
    rows.spaces = {4}  # space 5 is gone
    guest_record._let_go(holder)
    assert holder.deletion_requested_at and holder.deletion_username.startswith(guest_record.GUEST_MARK)


@pytest.mark.parametrize("label, path, expected", [
    ("makerspaces.GuestPass", "holder", {"created_at__gt"}), ("presence.PresenceSession", "account", {"started_at__gt"}),
    ("hardware_requests.HardwareRequestItem", "request__requester", {"request__created_at__gt"}),
    ("makerspaces.MembershipErasureRequest", "holder", {"created_at__gt"}),  # its own decision is no new row
])
def test_a_row_is_dated_by_itself_or_by_the_row_that_names_the_person(label, path, expected):
    found = guest_rows._since(apps.get_model(label), path, NOW)
    assert {name for name, _value in found.children if name.endswith("__gt")} == expected


def test_a_row_without_any_time_counts_as_knowing_the_person(monkeypatch):
    monkeypatch.setattr(guest_rows, "_made", lambda _model: ())
    assert guest_rows._since(GuestPass, "holder", NOW) is None


def test_the_purge_asks_under_the_lock_and_scrubs_nothing_when_the_record_is_kept(monkeypatch):
    asked, holder = [], _holder()
    monkeypatch.setattr(account_purge.transaction, "atomic", nullcontext)
    monkeypatch.setattr(account_purge, "User", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda **kw: asked.append(kw) or SimpleNamespace(get=lambda **_kw: holder))))
    monkeypatch.setattr(account_purge, "keep_if_known", lambda user: asked.append(user) or True)
    monkeypatch.setattr(account_purge, "alias_tenant_ids", lambda _user: pytest.fail("the purge went on"))
    account_purge.purge_account.__wrapped__(8, {})
    assert asked == [{}, holder]  # a full lock, not `no_key`, or another space could still add a row


def test_a_question_that_fails_leaves_out_that_guest_only(monkeypatch):
    asked, ended = [], []

    def question(user):
        asked.append(user)
        if user == 8:
            raise RuntimeError("no answer")
    chain = SimpleNamespace(values_list=lambda *_a, **_kw: [8, 9])
    chain.filter = lambda *_a, **_kw: chain
    monkeypatch.setattr(guest_record, "_approved", lambda: SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(values=lambda *_a: ()), values=lambda *_a: ()))
    monkeypatch.setattr(guest_record, "User", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_kw: chain, select_for_update=lambda: SimpleNamespace(get=lambda pk: pk)),
        _base_manager=SimpleNamespace(filter=lambda **_kw: SimpleNamespace(values_list=lambda *_a, **_k: [80]))))
    monkeypatch.setattr(guest_record.transaction, "atomic", nullcontext)
    monkeypatch.setattr(guest_record, "_next_kept", lambda _rows: [])
    monkeypatch.setattr(guest_record, "keep_if_known", question)
    monkeypatch.setattr("apps.accounts.apple_revocation.sweep_revocations", lambda: None)
    monkeypatch.setattr(account_purge, "end_for_deleted_accounts", lambda _counts, *, without: ended.append(without))
    monkeypatch.setattr(account_purge, "clear_late_returns", lambda _counts: None)
    monkeypatch.setattr(account_purge, "User", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(values_list=lambda *_a, **_k: SimpleNamespace(iterator=lambda: ())))))
    assert account_purge.purge_deleted_accounts()["failed"] == 1
    assert asked == [8, 9] and ended == [{8, 80}]


def test_nothing_of_the_guest_that_was_left_out_ends(monkeypatch):
    rows = SimpleNamespace(values_list=lambda *_a: [(4, 8), (4, 9), (5, 8)])
    rows.exclude = lambda **_kw: rows
    manager = SimpleNamespace(filter=lambda *_a, **_kw: rows)
    ended = []
    monkeypatch.setattr("apps.payments.models.DonationPledge.objects", manager)
    monkeypatch.setattr("apps.operations.models.ReportSchedule.objects", manager)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", lambda *_a, **_kw: nullcontext(True))
    monkeypatch.setattr("apps.core.lock_order.lock_makerspace_rows", lambda *_a, **_kw: SimpleNamespace(get=lambda: None))
    monkeypatch.setattr(repeating_ends, "end_repeating", lambda people, spaces, actor: ended.append((people, spaces)))
    repeating_ends.end_for_deleted_accounts({}, without={8})
    assert ended == [({9}, (4,))]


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


@pytest.mark.parametrize("counts, refusal", [
    ({}, None), ({"holder__isnull": 2}, "2 data erasure.*name a guest"), ({"told_at__isnull": 3}, "3 data erasure.*was told")])
def test_undoing_the_migration_never_drops_a_guest_request_or_the_proof_of_a_notice(counts, refusal):
    module = importlib.import_module("apps.makerspaces.migrations.0180_guest_erasure_requests")
    rows = SimpleNamespace(filter=lambda **kw: SimpleNamespace(
        count=lambda: 9 if list(kw.values()) != [False] else counts.get(*kw, 0)))
    registry = SimpleNamespace(get_model=lambda *_a: SimpleNamespace(objects=SimpleNamespace(using=lambda _alias: rows)))
    editor = SimpleNamespace(connection=SimpleNamespace(alias="default"))
    last = module.Migration.operations[-1]  # a reverse runs it first
    assert last.reversible and last.reverse_code is module.keep_guest_requests
    if refusal:
        with pytest.raises(IrreversibleError, match=refusal):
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
