"""backend-B07-r8 F2: nobody is linked to a closed or erased account, at the decision or at the run. No database."""
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.tenant_migration import link_targets
from apps.tenant_migration.insertion_errors import IdentityResolutionError
from apps.tenant_migration.protocol_errors import AccountUnlinkable
from apps.tenant_migration.views_common import protocol_error


def _link(number, account, **extra):
    return {"source_user_id": str(number), "identity_resolution": "link_existing", "membership_disposition": "import_membership",
            "target_user_id": account, **extra}


def test_a_link_to_an_account_that_is_not_live_is_refused_in_number_order(monkeypatch):
    # 40 is a live person, 41 a walk-in record; 42 is closed, so the query leaves it out.
    monkeypatch.setattr(link_targets, "linkable_accounts", lambda ids: {40: False, 41: True})
    decisions = [_link(12, 42), _link(3, 41, grant_staff_roles=True), _link(5, 40, grant_staff_roles=True), _link(7, 41),
                 {"source_user_id": "9", "identity_resolution": "create_walk_in", "membership_disposition": "import_membership"}]
    assert link_targets.link_refusals(decisions) == ["3", "12"]


def test_the_query_leaves_out_closed_erased_and_stub_accounts(monkeypatch):
    asked = {}

    def filter(*args, **kwargs):
        asked.update(kwargs)
        return SimpleNamespace(values_list=lambda *names: [(40, False)])

    from apps.accounts.models import User
    monkeypatch.setattr(User._base_manager, "filter", filter)
    assert link_targets.linkable_accounts([40, 42]) == {40: False}
    assert asked["deletion_requested_at__isnull"] is True and asked["account_purged_at__isnull"] is True
    assert asked["is_tenant_dump_stub"] is False and asked["retired_at__isnull"] is True and asked["merged_into__isnull"] is True


def _account(**changes):
    values = {"account_kind": "member", "retired_at": None, "merged_into_id": None, "deletion_requested_at": None,
              "account_purged_at": None, "is_tenant_dump_stub": False, "is_walk_in": False}
    return SimpleNamespace(**{**values, **changes})


@pytest.mark.parametrize("changes", [
    {"deletion_requested_at": timezone.now()}, {"account_purged_at": timezone.now()}, {"is_tenant_dump_stub": True},
    {"retired_at": timezone.now()}, {"merged_into_id": 9}, {"account_kind": "platform"},
])
def test_the_run_refuses_an_account_that_closed_in_the_meantime(changes):
    with pytest.raises(IdentityResolutionError, match="Account 42 here is closed"):
        link_targets.refuse_unlinkable(_account(**changes), SimpleNamespace(target_user_id=42, grant_staff_roles=False))


def test_the_run_refuses_staff_roles_for_a_walk_in_and_lets_a_live_person_through():
    with pytest.raises(IdentityResolutionError, match="walk-in record"):
        link_targets.refuse_unlinkable(_account(is_walk_in=True), SimpleNamespace(target_user_id=42, grant_staff_roles=True))
    link_targets.refuse_unlinkable(_account(is_walk_in=True), SimpleNamespace(target_user_id=42, grant_staff_roles=False))
    link_targets.refuse_unlinkable(_account(), SimpleNamespace(target_user_id=42, grant_staff_roles=True))


def test_the_console_gets_the_ids_in_plain_words():
    response = protocol_error(AccountUnlinkable(["3", "12"]))
    assert response.status_code == 400
    assert response.data["code"] == "account_unlinkable" and response.data["account_unlinkable"] == ["3", "12"]
    assert "closed, erased" in response.data["detail"]


def test_the_submit_refuses_a_closed_account_before_anything_else(monkeypatch, tmp_path):
    from contextlib import contextmanager

    from apps.tenant_migration import (
        archive_stream, decisions_check, identity_decision_validation, import_staging, services_import_job,
        services_import_staging,
    )

    @contextmanager
    def opened(_path, **_kwargs):
        yield tmp_path, frozenset()

    monkeypatch.setattr(services_import_job, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(services_import_staging, "rows_archive_path", lambda job: tmp_path / "rows")
    monkeypatch.setattr(import_staging, "decrypted_archive", opened)
    monkeypatch.setattr(archive_stream, "PortableArchive", lambda root: SimpleNamespace(
        root=root, rows=lambda _label: iter([{"id": 12, "email": "p12@example.test"}])))
    monkeypatch.setattr(identity_decision_validation, "validate_membership_dispositions", lambda archive, decisions: None)
    monkeypatch.setattr(link_targets, "linkable_accounts", lambda ids: {})

    def asked_later(*_args):
        raise AssertionError("a closed account is refused before the address checks")

    monkeypatch.setattr(decisions_check, "address_refusals", asked_later)
    with pytest.raises(AccountUnlinkable) as refused:
        services_import_job.submit_identity_decisions(actor=object(), job=SimpleNamespace(archive_path=""), decisions=[_link(12, 42)])
    assert refused.value.numbers == ["12"]
