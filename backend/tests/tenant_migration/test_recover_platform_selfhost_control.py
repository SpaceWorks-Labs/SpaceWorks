"""RECOVER-PLATFORM (decision 1217): the self-host move /control/ actions and run page, driven over HTTP from every status.

Statuses: requested, approved, exporting, exported, rejected, failed, cancelled. The API twin is proved in
`test_flow_audit_platform_selfhost_move.py`; this file drives the page the superadmin uses (the list actions
approve_moves / reject_moves and the per-move run page with its export, discard and download posts).
"""
import shutil
import subprocess

import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.tenant_migration import selfhost_move as moves
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import post_action, super_client
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)

# These tests are about what a move may do in each state, on a server that is able to move.
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("source_ready")]
S = SelfHostMoveRequest.Status
ALL = [s.value for s in S]
LABEL = "tenant_migration.selfhostmoverequest"
ZERO = "00000000-0000-0000-0000-000000000000"


def _move(status, **fields):
    return SelfHostMoveRequest.objects.create(
        makerspace=space(f"rcp-mv-{status}".replace("_", "-")), status=status, **fields)


def _audited(move, suffix):
    return AuditLog.objects.filter(action=f"selfhost_move.{suffix}", target_id=str(move.pk)).count()


def _errors(response):
    return [str(m) for m in get_messages(response.wsgi_request) if m.level_tag == "error"]


def _run(move):
    return reverse("admin:tenant_migration_selfhostmoverequest_run", args=[move.pk])


@pytest.fixture
def recipient(settings, tmp_path, monkeypatch):
    if not all(shutil.which(binary) for binary in ("age", "age-keygen")):
        pytest.skip("the export claim validates a real age recipient")
    keys = []
    for name in ("platform", "target"):
        identity = tmp_path / f"{name}.key"
        subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
        keys.append(subprocess.run(["age-keygen", "-y", str(identity)], check=True, capture_output=True,
                                   text=True).stdout.strip())
    settings.BACKUP_AGE_RECIPIENT = keys[0]
    dispatched = []
    monkeypatch.setattr(moves, "_dispatch", lambda *args: dispatched.append(args))
    return keys[1], dispatched


@pytest.mark.parametrize("status", ALL)
def test_the_run_page_export_post_claims_only_an_approved_or_failed_move(status, recipient,
                                                                          django_capture_on_commit_callbacks):
    key, dispatched = recipient
    move = _move(status)
    root, client = super_client()
    pii_access.open_grant(root, move.makerspace, "The space asked to move")  # decision 2235
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(_run(move), {"action": "export", "recipient": key})
    assert response.status_code == 302 and response["Location"] == _run(move)
    move.refresh_from_db()
    if status in (S.APPROVED, S.FAILED):
        assert move.status == S.EXPORTING and _audited(move, "export_started") == 1 and not _errors(response)
        assert len(dispatched) == 1
    else:
        assert move.status == status and _audited(move, "export_started") == 0 and not dispatched
        assert len(_errors(response)) == 1


@pytest.mark.parametrize("status", ALL)
@pytest.mark.parametrize("action,decided", [("approve_moves", S.APPROVED), ("reject_moves", S.REJECTED)])
def test_the_list_actions_decide_only_a_requested_move(status, action, decided):
    move = _move(status)
    root, client = super_client()
    response = post_action(client, LABEL, action, [move.pk])
    assert response.status_code == 302
    move.refresh_from_db()
    suffix = "approved" if action == "approve_moves" else "rejected"
    if status == S.REQUESTED:
        assert move.status == decided and move.decided_by_id == root.pk and _audited(move, suffix) == 1
        assert not _errors(response)
    else:
        assert move.status == status and move.decided_at is None and _audited(move, suffix) == 0
        assert len(_errors(response)) == 1


@pytest.mark.parametrize("status", ALL)
def test_the_run_page_shows_every_move_and_a_discard_post_removes_only_the_file(status, tmp_path):
    artifact = tmp_path / f"{status}.tar.age"
    artifact.write_bytes(b"x")
    move = _move(status, artifact_path=str(artifact), artifact_sha256="a" * 64)
    _root, client = super_client()
    assert client.get(_run(move)).status_code == 200
    discard = {"action": "discard", "confirm": move.makerspace.name}
    assert client.post(_run(move), discard).status_code == 302
    move.refresh_from_db()
    assert not artifact.exists() and move.artifact_path == "" and move.status == status
    assert _audited(move, "artifact_discarded") == 1
    assert client.post(_run(move), discard).status_code == 302
    assert _audited(move, "artifact_discarded") == 1


@pytest.mark.parametrize("typed", [{}, {"confirm": "another space"}])
def test_the_export_file_is_deleted_only_with_the_space_name_typed(typed, tmp_path):
    artifact = tmp_path / "kept.tar.age"
    artifact.write_bytes(b"x")
    move = _move(S.EXPORTED, artifact_path=str(artifact), artifact_sha256="a" * 64)
    _root, client = super_client()
    response = client.post(_run(move), {"action": "discard", **typed})
    assert response.status_code == 302 and len(_errors(response)) == 1
    assert artifact.exists() and _audited(move, "artifact_discarded") == 0


@pytest.mark.parametrize("status", ALL)
def test_the_run_page_download_post_serves_only_an_exported_file(status, tmp_path):
    artifact = tmp_path / f"{status}.tar.age"
    artifact.write_bytes(b"cipher")
    move = _move(status, artifact_path=str(artifact), artifact_sha256="a" * 64)
    _root, client = super_client()
    response = client.post(_run(move), {"action": "download"})
    if status == S.EXPORTED:
        assert response.status_code == 200 and b"".join(response.streaming_content) == b"cipher"
        assert _audited(move, "downloaded") == 1
    else:
        assert response.status_code == 404 and _audited(move, "downloaded") == 0


def test_an_unknown_move_is_a_404_on_the_run_page_while_a_real_one_answers_200():
    move = _move(S.REQUESTED)
    _root, client = super_client()
    assert client.get(_run(move)).status_code == 200
    assert client.get(reverse("admin:tenant_migration_selfhostmoverequest_run", args=[ZERO])).status_code == 404
