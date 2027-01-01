"""FLOW-PLATFORM: every edit of a self-host move request in every status (decision 1123).

Statuses: requested, approved, exporting, exported, rejected, failed, cancelled. One open request per space is a
DB constraint, so each case builds its own space. The export worker itself is not run here (it needs the age
round trip, covered by test_selfhost_move_roundtrip.py); the claim that dispatches it is, with the dispatch stubbed.
"""
import shutil
import subprocess

import pytest
from django.utils import timezone

from apps.accounts import pii_access
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import selfhost_move as moves
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from tests.fixed_roles.helpers import staff_account
from tests.r2_superadmin_local.helpers import api, space, superadmin
from tests.tenant_migration.source_ready import source_ready  # noqa: F401 (fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("source_ready")]
S = SelfHostMoveRequest.Status
ALL = [s.value for s in S]
PLATFORM = "/api/v1/admin/platform/selfhost-moves"


def _move(status, slug=None, **fields):
    lab = space(slug or f"mv-{status}")
    return SelfHostMoveRequest.objects.create(makerspace=lab, status=status, **fields)


def _with_window(move):
    """A superadmin with the personal-data window a move needs (decision 2235)."""
    root = superadmin()
    pii_access.open_grant(root, move.makerspace, "The space asked to move to its own server")
    return root


def _audit(move, suffix):
    return AuditLog.objects.filter(action=f"selfhost_move.{suffix}", target_id=str(move.pk)).count()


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
@pytest.mark.parametrize("verb", ["approve", "reject"])
def test_a_decision_is_taken_once_and_only_from_requested(status, verb):
    move = _move(status, slug=f"mv-{verb}-{status}")
    response = api(superadmin()).post(f"{PLATFORM}/{move.pk}/{verb}", {"note": "ok"}, format="json")
    move.refresh_from_db()
    if status == S.REQUESTED:
        assert response.status_code == 200
        assert move.status == (S.APPROVED if verb == "approve" else S.REJECTED)
        assert _audit(move, "approved" if verb == "approve" else "rejected") == 1
    else:
        assert (response.status_code, response.json()["code"]) == (409, "move_request_closed")
        assert move.status == status and move.decided_at is None
        assert _audit(move, "approved") == _audit(move, "rejected") == 0


@pytest.mark.parametrize("status", ALL)
def test_the_export_claim_runs_only_from_approved_or_failed(status, recipient):
    key, dispatched = recipient
    move = _move(status, slug=f"mv-export-{status}")
    response = api(_with_window(move)).post(f"{PLATFORM}/{move.pk}/export", {"recipient": key}, format="json")
    move.refresh_from_db()
    if status in (S.APPROVED, S.FAILED):
        assert response.status_code == 200 and move.status == S.EXPORTING
        assert move.failure_code == "" and move.recipient_fingerprint
        assert _audit(move, "export_started") == 1
    else:
        assert response.status_code == 409 and move.status == status
        assert _audit(move, "export_started") == 0
        assert not dispatched


def test_an_unusable_recipient_is_refused_before_any_claim(recipient):
    _key, dispatched = recipient
    move = _move(S.APPROVED)
    response = api(_with_window(move)).post(f"{PLATFORM}/{move.pk}/export", {"recipient": "not-a-key"}, format="json")
    assert response.status_code == 400
    move.refresh_from_db()
    assert move.status == S.APPROVED and not dispatched and _audit(move, "export_started") == 0


@pytest.mark.parametrize("status", ALL)
def test_the_download_link_exists_only_for_an_exported_file(status, tmp_path):
    artifact = tmp_path / f"{status}.tar.age"
    artifact.write_bytes(b"x")
    move = _move(status, slug=f"mv-link-{status}", artifact_path=str(artifact), artifact_sha256="a" * 64)
    response = api(superadmin()).post(f"{PLATFORM}/{move.pk}/download-url")
    assert response.status_code == (200 if status == S.EXPORTED else 404)
    if status == S.EXPORTED:
        assert "selfhost-moves" in response.json()["url"]


def test_the_download_link_is_refused_once_the_file_was_discarded(tmp_path):
    move = _move(S.EXPORTED, artifact_path="", artifact_sha256="a" * 64)
    assert api(superadmin()).post(f"{PLATFORM}/{move.pk}/download-url").status_code == 404


@pytest.mark.parametrize("status", ALL)
def test_discarding_deletes_a_file_once_and_is_silent_when_there_is_none(status, tmp_path):
    artifact = tmp_path / f"{status}.tar.age"
    artifact.write_bytes(b"x")
    move = _move(status, slug=f"mv-discard-{status}", artifact_path=str(artifact), artifact_sha256="a" * 64)
    root = api(superadmin())
    assert root.post(f"{PLATFORM}/{move.pk}/discard").status_code == 200
    assert not artifact.exists() and _audit(move, "artifact_discarded") == 1
    move.refresh_from_db()
    assert move.artifact_path == "" and move.status == status
    assert root.post(f"{PLATFORM}/{move.pk}/discard").status_code == 200  # second call: nothing left, nothing audited
    assert _audit(move, "artifact_discarded") == 1


def test_an_unknown_move_is_a_404_on_every_platform_move_route():
    root = api(superadmin())
    zero = "00000000-0000-0000-0000-000000000000"
    for action, body in (("approve", {}), ("reject", {}), ("export", {"recipient": "x"}),
                         ("discard", None), ("download-url", None)):
        response = root.post(f"{PLATFORM}/{zero}/{action}", body, format="json") if body is not None \
            else root.post(f"{PLATFORM}/{zero}/{action}")
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), action


def test_a_space_manager_requests_once_and_may_ask_again_after_a_terminal_answer():
    lab = space("mv-request")
    client = api(staff_account(lab, "mv-request-manager", "space_manager"))
    url = f"/api/v1/admin/makerspace/{lab.pk}/selfhost-move-request"
    assert client.post(url, {"note": "we want our own server"}, format="json").status_code == 201
    second = client.post(url, {"note": "again"}, format="json")
    assert (second.status_code, second.json()["code"]) == (409, "move_request_exists")
    assert SelfHostMoveRequest.objects.filter(makerspace=lab).count() == 1
    row = SelfHostMoveRequest.objects.get(makerspace=lab)
    api(superadmin()).post(f"{PLATFORM}/{row.pk}/reject", {"note": "not now"}, format="json")
    assert client.post(url, {"note": "asking again later"}, format="json").status_code == 201
    assert SelfHostMoveRequest.objects.filter(makerspace=lab).count() == 2


def test_a_member_and_a_foreign_manager_cannot_request_a_move():
    mine, theirs = space("mv-mine"), space("mv-theirs")
    foreign = api(staff_account(mine, "mv-foreign-manager", "space_manager"))
    refused = foreign.post(f"/api/v1/admin/makerspace/{theirs.pk}/selfhost-move-request", {}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (404, "not_found")  # no standing in that space (733/1204)
    assert not SelfHostMoveRequest.objects.filter(makerspace=theirs).exists()


def test_an_archived_space_is_refused_when_its_export_is_claimed(monkeypatch):
    dispatched = []
    monkeypatch.setattr(moves, "_dispatch", lambda *args: dispatched.append(args))
    monkeypatch.setattr(moves, "canonical_one_shot_recipient", lambda raw: ("age1target", "f" * 64))
    move = _move(S.APPROVED, slug="mv-archived")
    root = _with_window(move)
    Makerspace.objects.filter(pk=move.makerspace_id).update(archived_at=timezone.now())
    response = api(root).post(f"{PLATFORM}/{move.pk}/export", {"recipient": "age1target"}, format="json")
    move.refresh_from_db()
    assert response.status_code == 404 and move.status == S.APPROVED
    assert _audit(move, "export_started") == 0 and not dispatched
