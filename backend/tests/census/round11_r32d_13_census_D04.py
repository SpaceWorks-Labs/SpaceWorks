"""Round 32 lane D shard 13 (decisions 627, 760, 1016): tenant migration stamps, windows and thin tasks (worlds of ``tests/tenant_migration``), real function bodies.

* ``tenant_restore_api_clients.parse_approvals``  an operator approval is honoured while ``approved_at <= now < expires_at``: expired AT its expiry (``expires <= now``), not yet valid one microsecond before
  ``approved_at`` (``approved_at > now``), and an approval whose ``approved_at >= expires_at`` is refused outright
* ``tenant_dump_bootstrap.seed_default_roles``  every seeded role carries the call instant as ``created_at`` / ``updated_at``
* ``portable_staff.apply_staff_role``  a staff membership whose roles are not kept is revoked at the call instant; an existing ``revoked_at`` is preserved, never re-stamped
* ``views_selfhost_moves_platform.PlatformMoveDownloadLinkView.post``  the signed link is advertised as valid for 300 elapsed seconds from the call instant
* ``object_manifest._validate_record``  (no clock) a shape validator: the expiry tombstone is a string flag, never compared with a time, and ``timezone.now`` is never read
* ``tasks.stage_import_job_task`` / ``tasks.run_selfhost_move_export_task``  (no database) forward their ids to the service and return its status; they read no clock
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def approvals(case, patch):
    from apps.tenant_migration import tenant_restore_api_clients as clients
    from apps.tenant_migration.tenant_restore_types import TenantRestoreRefused
    from tests.tenant_migration.test_api_client_contract_d8 import _approval, _catalog
    expires = case.bounds[1]
    approved = expires - HOUR
    catalog, capture_id = _catalog(), uuid4()

    def parse(now, **overrides):
        record = _approval(catalog, capture_id=capture_id, approved_at=overrides.pop("approved_at", approved).isoformat(),
                           expires_at=overrides.pop("expires_at", expires).isoformat())
        return clients.parse_approvals({"version": 1, "approvals": [record]}, artifact_sha256="a" * 64, capture_id=capture_id, catalog=catalog, now=now)
    for now, honoured in ((approved - EDGE, False), (approved, True), (expires - EDGE, True), (expires, False), (expires + EDGE, False)):
        if honoured:
            parse(now)
        else:
            with pytest.raises(TenantRestoreRefused):
                parse(now)
    with pytest.raises(TenantRestoreRefused):
        parse(approved, approved_at=expires)


def seed_roles(case, patch):
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.tenant_dump_bootstrap import seed_default_roles
    for at in edges(case):
        space = Makerspace.objects.create(name="Seed", slug="r32d-seed-" + uuid4().hex[:8])
        space.roles.all().delete()
        freeze(patch, at)
        ids = seed_default_roles("default", space.pk)
        rows = list(space.roles.values_list("created_at", "updated_at"))
        assert ids and len(rows) == len(ids) and set(rows) == {(at, at)}, (case.name, at)


def staff_role(case, patch):
    from apps.tenant_migration import portable_staff
    patch.setattr(portable_staff, "staff_roles_kept", lambda job, user_id, unproven: False)
    model = NS(_meta=NS(label=portable_staff.MEMBERSHIP))
    for at in edges(case):
        freeze(patch, at)
        row = {"status": "active"}
        assert portable_staff.apply_staff_role(model, {"_staff_account": True, "user_id": 1}, row, None, job=object()) is True
        assert row == {"status": "revoked", "revoked_at": at}, (case.name, at)
        earlier = at - timedelta(days=9)
        kept = {"status": "active", "revoked_at": earlier}
        portable_staff.apply_staff_role(model, {"_staff_account": True, "user_id": 1}, kept, None, job=object())
        assert kept["revoked_at"] == earlier, (case.name, "an existing revocation instant is preserved")
        assert portable_staff.apply_staff_role(model, {}, {"status": "active"}, None, job=object()) is False


def download_link(case, patch):
    from rest_framework.request import Request
    from rest_framework.test import APIRequestFactory
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
    from apps.tenant_migration.views_selfhost_moves_platform import LINK_SECONDS, PlatformMoveDownloadLinkView
    assert LINK_SECONDS == 300
    space = Makerspace.objects.create(name="Move", slug="r32d-move-" + uuid4().hex[:8])
    admin = User.objects.create_user(username="r32d-admin-" + uuid4().hex[:8])
    move = SelfHostMoveRequest.objects.create(makerspace=space, status=SelfHostMoveRequest.Status.EXPORTED, artifact_path="moves/r32d.tar.age", artifact_sha256="b" * 64)
    for at in edges(case):
        freeze(patch, at)
        request = Request(APIRequestFactory().post("/"))
        request.user = admin
        answer = PlatformMoveDownloadLinkView().post(request, move.pk)
        assert answer.status_code == 200 and answer.data["expires_at"] == at + timedelta(seconds=300) and "/" in answer.data["url"], (case.name, at)
    SelfHostMoveRequest.objects.filter(pk=move.pk).update(status=SelfHostMoveRequest.Status.REQUESTED)
    assert PlatformMoveDownloadLinkView().post(request, move.pk).status_code == 404


def validate_record(case, patch):
    from django.utils import timezone
    from apps.tenant_migration import object_manifest
    clock = []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    live = {"bucket_kind": "private", "source_key": "evidence/1/a", "size": 3, "sha256": "a" * 64, "version_id": "v1"}
    object_manifest._validate_record(live, 1)
    tomb = {"bucket_kind": "private", "source_key": "evidence/1/b", "size": 0, "sha256": "", "version_id": "v2", "retention_state": "expired",
            "object_expired_at": case.now.isoformat(), "expired_size_bytes": 9}
    object_manifest._validate_record(tomb, 2)
    for bad in ({**tomb, "object_expired_at": 12}, {**live, "retention_state": "live", "object_expired_at": "x"}, {**tomb, "size": 4}):
        with pytest.raises(object_manifest.ArchiveFormatError):
            object_manifest._validate_record(bad, 3)
    assert clock == [], case.name


def stage_task(case, patch):
    from django.utils import timezone
    from apps.tenant_migration import tasks
    clock = []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr(tasks, "stage_import_job", lambda job_id, actor_id: NS(status="staged") if job_id == 1 else None)
    assert tasks.stage_import_job_task(1, 5) == "staged" and tasks.stage_import_job_task(2, 5) is None and clock == [], case.name


def move_export_task(case, patch):
    from django.utils import timezone
    from apps.tenant_migration import tasks
    clock, seen = [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr("apps.tenant_migration.selfhost_move.run_export", lambda move_id, recipient, actor_id, attempt=None: seen.append((move_id, recipient, actor_id)) or NS(status="exported"))
    assert tasks.run_selfhost_move_export_task("m1", "age1xyz", 7) == "exported" and seen == [("m1", "age1xyz", 7)] and clock == [], case.name


_T = "tenant_migration."
CASES = {
    key(_T + "tenant_restore_api_clients", "parse_approvals"): approvals,
    key(_T + "tenant_dump_bootstrap", "seed_default_roles"): seed_roles,
    key(_T + "portable_staff", "apply_staff_role"): staff_role,
    key(_T + "views_selfhost_moves_platform", "PlatformMoveDownloadLinkView.post"): download_link,
    key(_T + "object_manifest", "_validate_record"): validate_record,
    key(_T + "tasks", "stage_import_job_task"): stage_task,
    key(_T + "tasks", "run_selfhost_move_export_task"): move_export_task,
}
DATABASE_CASES = {key(_T + name, attr) for name, attr in (("tenant_restore_api_clients", "parse_approvals"), ("tenant_dump_bootstrap", "seed_default_roles"),
                                                       ("views_selfhost_moves_platform", "PlatformMoveDownloadLinkView.post"), ("tasks", "stage_import_job_task"), ("tasks", "run_selfhost_move_export_task"))}
