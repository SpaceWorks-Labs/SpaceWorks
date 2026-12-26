"""The console learns who arrives without an address before the import runs (import-without-address), no database."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.accounts.models import User
from apps.tenant_migration import (
    archive_stream, decisions_check, identity_decision_validation, import_staging, services_import_job,
    services_import_staging,
)
from apps.tenant_migration.protocol_errors import AddressHeldHere
from apps.tenant_migration.views_common import protocol_error

PEOPLE = {str(number): {"id": number, "email": f"p{number}@example.test"} for number in (3, 12, 13, 14, 15)}


def _decision(number, resolution="create_walk_in", **extra):
    return {"source_user_id": str(number), "identity_resolution": resolution, "membership_disposition": "import_membership",
            "target_user_id": 7 if resolution == "link_existing" else None, **extra}


@pytest.fixture
def held(monkeypatch):
    """Every address is held here; the test decides who signs in."""
    asked = []

    def holders(rows):
        asked.append([row["id"] for row in rows])
        return {str(row["id"]): (40, True) for row in rows}

    monkeypatch.setattr(decisions_check, "address_holders", holders)
    return asked


def test_only_created_people_with_a_sign_in_and_no_choice_are_refused_in_number_order(held):
    decisions = [_decision(12), _decision(3), _decision(13, "link_existing"), _decision(14, without_address=True), _decision(15)]
    assert decisions_check.address_refusals(decisions, PEOPLE, {"3", "12", "13", "14"}) == ["3", "12"]
    # 15 has no sign-in: created as a walk-in, so its address is never asked about.
    assert held == [[12, 3]]


def test_without_address_ends_the_refusal(held):
    assert decisions_check.address_refusals([_decision(12, without_address=True)], PEOPLE, {"12"}) == []


def test_the_submit_is_refused_with_the_ids_before_anything_is_stored(held, monkeypatch, tmp_path):
    @contextmanager
    def opened(_path, **_kwargs):
        yield tmp_path, frozenset()

    monkeypatch.setattr(services_import_job, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(services_import_staging, "rows_archive_path", lambda job: tmp_path / "rows")
    monkeypatch.setattr(import_staging, "decrypted_archive", opened)
    monkeypatch.setattr(archive_stream, "PortableArchive", lambda root: SimpleNamespace(
        root=root, rows=lambda _label: iter(PEOPLE.values())))
    monkeypatch.setattr(identity_decision_validation, "validate_membership_dispositions", lambda archive, decisions: None)
    monkeypatch.setattr(decisions_check, "signs_in_ids", lambda portable: {"12", "14"})

    def no_write(*_args, **_kwargs):
        raise AssertionError("nothing is stored when people are refused")

    monkeypatch.setattr(services_import_job.transaction, "atomic", no_write)
    decisions = [_decision(number) for number in (3, 12, 13, 15)] + [_decision(14, without_address=True)]
    with pytest.raises(AddressHeldHere) as refused:
        services_import_job.submit_identity_decisions(actor=object(), job=SimpleNamespace(archive_path=""), decisions=decisions)
    assert refused.value.numbers == ["12"]


def test_a_link_to_another_address_stops_the_submit_too(monkeypatch, tmp_path):
    """backend-B07-r6 F2: the real submit, with an account here whose address differs."""
    from apps.tenant_migration.protocol_errors import AddressDiffers

    @contextmanager
    def opened(_path, **_kwargs):
        yield tmp_path, frozenset()

    monkeypatch.setattr(services_import_job, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(services_import_staging, "rows_archive_path", lambda job: tmp_path / "rows")
    monkeypatch.setattr(import_staging, "decrypted_archive", opened)
    monkeypatch.setattr(archive_stream, "PortableArchive", lambda root: SimpleNamespace(
        root=root, rows=lambda _label: iter([PEOPLE["13"]])))
    monkeypatch.setattr(identity_decision_validation, "validate_membership_dispositions", lambda archive, decisions: None)
    monkeypatch.setattr(User._base_manager, "filter", lambda pk__in: SimpleNamespace(
        values_list=lambda *_names: [(7, "another@example.test")]))
    # Account 7 is a live person here, so the closed-account check (backend-B07-r8 F2) lets the link through.
    monkeypatch.setattr("apps.tenant_migration.link_targets.linkable_accounts", lambda ids: {7: False})
    with pytest.raises(AddressDiffers) as refused:
        services_import_job.submit_identity_decisions(
            actor=object(), job=SimpleNamespace(archive_path=""), decisions=[_decision(13, "link_existing")])
    assert refused.value.numbers == ["13"]


def test_the_refusal_names_the_people_by_archived_id():
    response = protocol_error(AddressHeldHere(["3", "12"]))
    assert response.status_code == 400
    assert response.data["code"] == "address_held_here"
    assert response.data["address_held"] == ["3", "12"]
    assert "walk-in without address or sign-in" in response.data["detail"]
