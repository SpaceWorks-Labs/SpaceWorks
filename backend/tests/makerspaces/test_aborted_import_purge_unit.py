"""An aborted import can be purged; one that is importing or could still be switched over to cannot (decision 2305)."""
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import UUID

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.accounts.models import User
from apps.core.makerspace_admission import archived_authority, archived_write_authority
from apps.makerspaces import lifecycle_purge
from apps.makerspaces.models import Makerspace
from apps.space_controls import views_lifecycle
from apps.space_controls.errors import SpaceControlConflict
from apps.tenant_migration import aborted_import_purge, moved_out_notice

State = Makerspace.LifecycleState


def space(state, archived=False):
    row = Makerspace(pk=7, slug="north-lab", lifecycle_state=state, archived_at=timezone.now() if archived else None)
    row._state.adding, row._state.db = False, "default"
    return row


class Admitted(Exception):
    pass


@pytest.fixture
def purge(monkeypatch):
    """Run the purge up to its write admission, without a database."""
    asked = []
    cursor = SimpleNamespace(execute=lambda *args: None)
    monkeypatch.setattr(lifecycle_purge, "connection", SimpleNamespace(cursor=lambda: nullcontext(cursor)))
    monkeypatch.setattr(lifecycle_purge, "require_current_platform_superadmin", lambda actor, lock=False: actor)
    monkeypatch.setattr("apps.card_designs.org_default_home.rehome_before_purge", lambda *args: None)
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge_money.require_money_settled",
                        lambda locked: asked.append("money"))
    monkeypatch.setattr("apps.managed_hosting.purge_hold.require_returned", lambda *args: None)
    monkeypatch.setattr(moved_out_notice, "moved_out", lambda locked: None)
    monkeypatch.setattr(aborted_import_purge, "require_signed_abort", lambda locked: asked.append("abort"))

    def admit(*args):
        raise Admitted

    monkeypatch.setattr(lifecycle_purge, "archived_write_authority", admit)
    return lambda row: (lifecycle_purge.purge_locked(row, User(pk=1), None), asked), asked


def test_an_aborted_import_is_purged_without_an_archive_step(purge):
    run, asked = purge
    with pytest.raises(Admitted):
        run(space(State.ABORTED))
    assert asked == ["abort"]


@pytest.mark.parametrize("state", [State.IMPORTING, State.ACTIVE, State.SUSPENDED])
def test_a_space_that_is_importing_or_open_is_still_refused(purge, state):
    run, asked = purge
    with pytest.raises(ValidationError):
        run(space(state))
    assert asked == []


def test_an_archived_space_still_has_to_settle_its_money(purge):
    run, asked = purge
    with pytest.raises(Admitted):
        run(space(State.ACTIVE, archived=True))
    assert asked == ["money"]


def test_the_purge_locks_the_parents_before_the_acting_account(monkeypatch):
    """Lock order: event, booking and message parents, then accounts, then their rows. A demoted actor deletes nothing."""
    order = []

    def note(name):
        return lambda *args, **kwargs: order.append(name)

    def recheck(actor, *, lock=False):
        order.append("actor")
        raise PermissionDenied if lock else AssertionError("the account must be locked here")

    monkeypatch.setattr("apps.makerspaces.purge_events_programme.lock_event_parents", note("events"))
    monkeypatch.setattr("apps.makerspaces.module_purge_collectors_single_model.lock_booking_parents", note("bookings"))
    monkeypatch.setattr("apps.integrations.notification_privacy.lock_channel_purge_settings", note("messages"))
    monkeypatch.setattr("apps.makerspaces.purge_row_locks.lock_template_parents", note("templates"))
    monkeypatch.setattr("apps.makerspaces.module_purge_collectors_single_model.lock_booking_rows", note("booking rows"))
    monkeypatch.setattr(lifecycle_purge, "require_current_platform_superadmin", recheck)
    monkeypatch.setattr(lifecycle_purge, "_delete_object_graph", note("deleted"))
    with pytest.raises(PermissionDenied):
        lifecycle_purge._purge_admitted(space(State.ACTIVE, archived=True), User(pk=1), note("photos"))
    assert order == ["events", "bookings", "messages", "templates", "actor"]


class Rows(list):
    def __getattr__(self, name):
        return lambda *args, **kwargs: self


JOB = UUID(int=5)


@pytest.mark.parametrize("jobs, signed, allowed", [
    ([("completed", JOB)], [JOB], True),
    ([("completed", JOB)], [], False),
    ([("finalizing", JOB)], [JOB], False),
    ([], [JOB], False),
])
def test_only_a_signed_abort_ends_the_move(monkeypatch, jobs, signed, allowed):
    rows = Rows(SimpleNamespace(status=status, pk=pk, run_request={}) for status, pk in jobs)
    monkeypatch.setattr(aborted_import_purge.TenantImportJob, "objects", rows)
    monkeypatch.setattr(aborted_import_purge.MigrationReceipt, "objects", Rows(signed))
    with nullcontext() if allowed else pytest.raises(ValidationError) as refused:
        aborted_import_purge.require_signed_abort(space(State.ABORTED))
    assert allowed or refused.value.code == "import_not_aborted"


@pytest.mark.parametrize("state, kind, allowed", [
    (State.ABORTED, "purge", True), (State.ABORTED, "archived_cleanup", False), (State.IMPORTING, "purge", False)])
def test_write_authority_for_an_aborted_import_is_for_the_purge_only(monkeypatch, state, kind, allowed):
    cursor = SimpleNamespace(execute=lambda *args: None, fetchone=lambda: ("7",))
    db = SimpleNamespace(alias="default", atomic_blocks=["block"], cursor=lambda: nullcontext(cursor))
    monkeypatch.setattr("django.db.connections", {"default": db})
    with nullcontext() if allowed else pytest.raises(ValueError):
        with archived_write_authority(space(state), kind):
            assert archived_authority(7) == "purge"


def test_the_console_route_offers_the_same(monkeypatch):
    purged = []
    monkeypatch.setattr("apps.makerspaces.lifecycle.purge", lambda row, actor, confirm_moved=False: purged.append(row.lifecycle_state))
    monkeypatch.setattr(views_lifecycle, "control_context", nullcontext)
    monkeypatch.setattr(views_lifecycle, "is_archived", lambda row: False)
    for state in (State.ABORTED, State.IMPORTING):
        monkeypatch.setattr(Makerspace, "objects", SimpleNamespace(get=lambda pk, state=state: space(state)))
        with nullcontext() if state == State.ABORTED else pytest.raises(SpaceControlConflict):
            views_lifecycle.PurgeView().run(User(pk=1), 7, {"confirm_slug": "north-lab", "confirm_moved": False})
    assert purged == [State.ABORTED]


def test_every_table_that_points_at_an_account_counts_as_a_tie():
    """Hidden relations (related_name="+") included, or a person someone still needs would be deleted."""
    seen = {relation.related_model._meta.label for relation in User._meta.get_fields(include_hidden=True)
            if relation.auto_created and not relation.concrete}
    assert aborted_import_purge.OWN_ROWS <= seen
    assert {"tenant_migration.SelfHostMoveRequest", "makerspaces.MakerspaceMembership"} <= seen


def test_a_merged_shell_is_deleted_only_inside_this_purge():
    from importlib import import_module
    migration = import_module("apps.tenant_migration.migrations.0020_aborted_import_people")
    forward = migration.Migration.operations[0].sql
    assert forward.count(aborted_import_purge.PEOPLE_PURGE_GUC) == 2 and "app.tenant_purge_makerspace_id" in forward
    assert "Inert shells are retained, never deleted" in forward


OWED = {"pending_payments": {"usd": "12.50"}, "open_event_payouts_minor": {}}


@pytest.mark.parametrize("state, unrecorded, amounts, texts", [
    (State.ABORTED, False, OWED, ["deleted too", "12.50 USD", "settled on the old server"]),
    (State.ABORTED, True, {"pending_payments": {}}, ["so they stay"]),
    (State.ACTIVE, False, OWED, [])])
def test_the_superadmin_is_told_what_goes_with_the_copy(monkeypatch, state, unrecorded, amounts, texts):
    from apps.tenant_migration.models import ImportIdentityDecision
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge_money.unsettled_money", lambda _space: amounts)
    monkeypatch.setattr(ImportIdentityDecision, "objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(exists=lambda: unrecorded)))
    lines = aborted_import_purge.notice_lines(space(state))
    assert len(lines) == len(texts) and all(text in line for text, line in zip(texts, lines))


def test_the_confirmation_page_shows_those_lines():
    from django.template.loader import render_to_string
    page = render_to_string("admin/makerspaces/purge_confirmation.html", {
        "impacts": [{"object": space(State.ABORTED), "import_lines": ["They stay."]}]})
    assert "They stay." in page


def test_a_restriction_or_a_fact_added_here_keeps_the_account():
    where = str(User._base_manager.filter(aborted_import_purge._unchanged_here()).query)
    for part in ('"access_status" = active', '"account_kind" = staff', '"is_tenant_dump_stub"', '"telegram_user_id" = ',
                 '"email_verified_at" IS NULL', '"phone_verified_at" IS NULL', '"self_registered_at" IS NULL'):
        assert part in where


def test_the_deleted_accounts_are_declared_as_a_snapshot():
    from apps.tenant_migration.audit_references_meta_snapshots import SNAPSHOT_AUDIT_EDGES
    assert ("makerspace.purged", "deleted_user_ids") in SNAPSHOT_AUDIT_EDGES
