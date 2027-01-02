"""Every start of a move refuses first what the pause would refuse later (decision 2399). No database."""
from unittest.mock import create_autospec
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.tenant_migration import (
    archive_envelope, preflight, selfhost_move, services_export_job,
)
from apps.tenant_migration.preflight import SourcePreflightError
from apps.tenant_migration.views_common import protocol_error

SPACE = SimpleNamespace(pk=7)
MOVE = SimpleNamespace(makerspace=SPACE, makerspace_id=7, pk=1)
ROOT = SimpleNamespace(is_superuser=True)


@pytest.fixture
def encryption_off(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(selfhost_move, "lock_makerspace", create_autospec(selfhost_move.lock_makerspace, side_effect=AssertionError("nothing is recorded")))
    monkeypatch.setattr(selfhost_move, "require_move_window", lambda *_: None)
    monkeypatch.setattr(selfhost_move, "_require_superadmin", lambda _actor: None)
    monkeypatch.setattr(selfhost_move, "canonical_one_shot_recipient", lambda _raw: ("age1x", "f"))
    monkeypatch.setattr(services_export_job, "canonical_recipient", lambda raw: raw)


@pytest.mark.parametrize("start", [
    lambda: selfhost_move.request_move(ROOT, SPACE),
    lambda: selfhost_move.decide(ROOT, MOVE, approve=True),
    lambda: selfhost_move.start_export(ROOT, MOVE, "age1x"),
], ids=["request", "approve", "export"])
def test_a_self_host_move_is_refused_with_a_typed_conflict(encryption_off, start):
    with pytest.raises(selfhost_move.MoveConflict) as refused:
        start()
    assert (refused.value.status_code, refused.value.code) == (409, "source_encryption_off")
    assert "encryption of personal data is off" in str(refused.value.detail["detail"])


def test_an_export_is_refused_before_anything_is_recorded(encryption_off):
    with pytest.raises(SourcePreflightError) as refused:
        services_export_job.create_migration_export_job(
            actor=ROOT, makerspace=SPACE, approval=None, target_age_recipient="age1x")
    response = protocol_error(refused.value)
    assert (response.status_code, response.data["code"]) == (409, "source_encryption_off")


def test_the_archive_is_refused_before_the_pause(encryption_off, monkeypatch, tmp_path):
    monkeypatch.setattr(archive_envelope, "assert_not_retired", lambda _: None)
    monkeypatch.setattr(archive_envelope, "_require_binary", lambda _: None)
    monkeypatch.setattr(archive_envelope, "quiesced_snapshot", Mock(side_effect=AssertionError("paused")))
    with pytest.raises(SourcePreflightError):
        archive_envelope.build_tenant_migration_archive(
            SPACE, tmp_path / "out.tar.age", recipient="age1x", disclosure_approval=object())


@pytest.mark.parametrize("start", ["request", "export"])
def test_a_start_does_not_read_the_rows(settings, monkeypatch, start):
    """The scan of every row with personal data belongs to the job, under the pause."""
    settings.PII_ENCRYPTION_ENABLED = True
    scan = Mock(side_effect=AssertionError("row scan inside the request"))
    monkeypatch.setattr(preflight, "_check_live_envelopes", scan)
    ready = Mock(side_effect=RuntimeError("past the check"))
    if start == "request":
        monkeypatch.setattr(selfhost_move, "check_server_can_move", ready)
        call = lambda: selfhost_move.request_move(ROOT, SPACE)  # noqa: E731
    else:
        monkeypatch.setattr(services_export_job, "check_server_can_move", ready)
        monkeypatch.setattr(services_export_job, "canonical_recipient", lambda raw: raw)
        call = lambda: services_export_job.create_migration_export_job(  # noqa: E731
            actor=ROOT, makerspace=SPACE, approval=None, target_age_recipient="age1x")
    with pytest.raises(RuntimeError, match="past the check"):
        call()
    scan.assert_not_called()


def test_a_space_without_one_active_key_is_refused_before_storage_is_asked(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = True
    monkeypatch.setattr(preflight, "_keys_for", lambda _: [])
    monkeypatch.setattr(preflight.storage, "ensure_versioning_or_quiescence", Mock(side_effect=AssertionError))
    with pytest.raises(SourcePreflightError) as refused:
        preflight.check_server_can_move(SPACE)
    assert (refused.value.check, refused.value.code) == ("exactly_one_active_key", "source_preflight_failed")
