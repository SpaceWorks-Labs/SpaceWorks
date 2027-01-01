"""No staff role comes back with a visitor record that becomes an account (backend-B07-r6 F1). No database."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.accounts import staff_account_lifecycle, transition_services
from apps.makerspaces.models import MakerspaceMembership
from apps.tenant_migration import identity_resolution, portable_staff
from apps.tenant_migration.import_report_lines import report_lines


@pytest.mark.parametrize("without_address, status, kept", [
    (frozenset({"12"}), "revoked", False), (frozenset(), "active", True), (frozenset({"13"}), "active", True)])
def test_a_person_without_their_address_arrives_without_the_role(monkeypatch, without_address, status, kept):
    decision = SimpleNamespace(identity_resolution="create_walk_in", grant_staff_roles=False,
                               IdentityResolution=SimpleNamespace(LINK_EXISTING="link_existing"))
    monkeypatch.setattr(identity_resolution, "decision_for_source_user", lambda job, number: decision)
    assert portable_staff.staff_roles_kept(object(), 12, without_address) is kept
    target = SimpleNamespace(roles=SimpleNamespace(get=lambda **_kw: SimpleNamespace(pk=5)))
    references = SimpleNamespace(without_address=without_address, staff_roles_left_out=[])
    row = {"status": "active"}
    source = {"_staff_account": True, "_staff_role_slug": "space_manager", "user_id": 12}
    assert portable_staff.apply_staff_role(MakerspaceMembership, source, row, target, object(), references) is True
    assert row["status"] == status and bool(row.get("revoked_at")) is not kept
    assert references.staff_roles_left_out == ([] if kept else [("12", "space_manager")])


def test_a_role_that_had_ended_before_is_not_reported(monkeypatch):
    target = SimpleNamespace(roles=SimpleNamespace(get=lambda **_kw: SimpleNamespace(pk=5)))
    references = SimpleNamespace(without_address=frozenset({"12"}), staff_roles_left_out=[])
    row = {"status": "revoked", "revoked_at": "then"}
    portable_staff.apply_staff_role(MakerspaceMembership, {
        "_staff_account": True, "_staff_role_slug": "space_manager", "user_id": 12}, row, target, object(), references)
    assert row["revoked_at"] == "then" and references.staff_roles_left_out == []


def test_the_report_and_the_audit_log_name_whose_role_was_left_out(monkeypatch):
    written = []
    monkeypatch.setattr("apps.audit.services.record", lambda actor, action, **kw: written.append((action, kw["meta"])))
    monkeypatch.setattr(transition_services.User._base_manager, "get", lambda pk: SimpleNamespace(pk=pk))
    references = SimpleNamespace(staff_roles_left_out=[("12", "space_manager"), ("3", "inventory_manager")])
    people = portable_staff.record_left_out(
        SimpleNamespace(pk="job-1", actor=None), None, references, SimpleNamespace(lookup=lambda _m, number: 90 + int(number)))
    assert [(row["source_user_id"], row["target_user_id"]) for row in people] == [("3", 93), ("12", 102)]
    assert written[1] == ("tenant_migration.staff_roles_left_out",
                          {"import_id": "job-1", "source_user_id": "12", "role": "space_manager"})
    lines = list(report_lines({"staff_roles_left_out": people}))
    assert lines[1].startswith("Entry 12 arrived as account 102 without the staff role space_manager.")


class Rows(list):
    select_for_update = select_related = filter = order_by = lambda self, *_a, **_kw: self


def test_the_step_to_an_account_ends_every_live_staff_role(monkeypatch):
    """The real transition, for all of its callers: the mailed link, /control/ and the first single sign-on."""
    done, saved = [], []
    space = SimpleNamespace(pk=3)
    role = SimpleNamespace(pk=8, makerspace=space, status="active", save=lambda update_fields: saved.append(update_fields))
    user = SimpleNamespace(pk=7, email="", is_walk_in=True, save=lambda update_fields: None)
    monkeypatch.setattr(transition_services, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(transition_services, "connection", SimpleNamespace(
        cursor=lambda: nullcontext(SimpleNamespace(execute=lambda *_a: None))))
    monkeypatch.setattr(transition_services, "_REVOCATION_HOOKS", {})
    monkeypatch.setattr(transition_services, "lock_walk_in_tenants", lambda _pk: None)
    monkeypatch.setattr(transition_services, "is_person", lambda _user: True)
    monkeypatch.setattr(transition_services, "blacklist_outstanding_tokens", lambda _user: None)
    monkeypatch.setattr(transition_services, "User", SimpleNamespace(
        objects=SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda pk: user))))
    monkeypatch.setattr(MakerspaceMembership, "staff_tracks", Rows([role]))
    monkeypatch.setattr("apps.card_designs.staff_card_hooks.after_access_ended", lambda actor, row: done.append("card"))
    monkeypatch.setattr("apps.makerspaces.public_profile_handles.claim_for_signup", lambda *_a, **_more: None)
    monkeypatch.setattr(transition_services.audit, "record", lambda actor, action, **kw: done.append((action, kw.get("meta"))))
    assert transition_services.transition_walk_in_to_account(user, actor=None) is user
    assert role.status == "revoked" and role.revoked_at and "status" in saved[0]
    assert done == [("staff_role.revoked", {"membership_id": 8, "reason": "The record became an account"}), "card",
                    ("member.walk_in_transitioned", None)]


def test_a_revoked_role_is_not_given_back_to_a_record(monkeypatch):
    row = SimpleNamespace(pk=8, user_id=7, user=None, status="revoked")
    record = SimpleNamespace(is_active=True, access_status="active", deletion_requested_at=None, is_walk_in=True)
    module = staff_account_lifecycle
    monkeypatch.setattr(module, "staff_write", lambda _space: nullcontext())
    monkeypatch.setattr(module, "scoped_space", lambda actor, _space, lock: (SimpleNamespace(pk=3), actor))
    monkeypatch.setattr(module, "target_row", lambda *_a, **_kw: row)
    monkeypatch.setattr(module, "require_authority", lambda *_a, **_kw: None)
    monkeypatch.setattr(module.User, "objects", SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(get=lambda pk: record)))
    with pytest.raises(ValidationError, match="active personal account"):
        module.restore(object(), 3, 8)
    assert row.status == "revoked"
