"""RECOVER-PLATFORM (decision 1217): the platform /control/ list actions refuse every non-superadmin, over HTTP.

One test per action, each naming its action so the guard can tie it to its cell. The rows are real; the gate is the
same for all (anonymous 302, member and Space Manager 403) and no table moves.
"""
import pytest

from apps.apiclients.models import ApiKeyRequest
from apps.audit.models import AuditLog
from apps.backup.models import BackupDestination
from apps.hosting_requests.models import HostingRequest
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from tests.backup.offsite_test_support import make_destination
from tests.hosting_requests.helpers import public_row
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import refused_everywhere

pytestmark = pytest.mark.django_db


def _audit():
    return list(AuditLog.objects.exclude(action="rls.capability_used").values_list("pk", "action"))


def _destinations():
    return list(BackupDestination.objects.order_by("pk").values()), _audit()


@pytest.mark.parametrize("action", ["retire_destinations", "test_destinations"])
def test_backup_destination_actions_refuse_anonymous_member_and_space_manager(action):
    lab = space("rcp-dest-lab")
    row = make_destination("rcp-bucket")
    refused_everywhere("backup.backupdestination", action, [row.pk], lab, _destinations)
    row.refresh_from_db()
    assert row.retired_at is None and row.enabled


@pytest.mark.usefixtures("managed")
@pytest.mark.parametrize("action,extra", [
    ("approve_and_create_selected", {"confirm_decision": "1"}),
    ("reject_selected", {"confirm_decision": "1", "rejection_reason": "Not a fit for this platform."}),
    ("request_changes_selected", {"confirm_decision": "1", "rejection_reason": "Describe the equipment."}),
])
def test_hosting_request_decision_actions_refuse_anonymous_member_and_space_manager(action, extra):
    lab = space("rcp-hosting-lab")
    row, _ = public_row()
    snapshot = lambda: (list(HostingRequest.objects.values("pk", "status", "created_makerspace_id")), _audit())  # noqa: E731
    refused_everywhere("hosting_requests.hostingrequest", action, [row.pk], lab, snapshot, **extra)
    row.refresh_from_db()
    assert row.status == HostingRequest.Status.SUBMITTED and row.created_makerspace_id is None


@pytest.mark.parametrize("action", ["approve_moves", "reject_moves"])
def test_self_host_move_decision_actions_refuse_anonymous_member_and_space_manager(action):
    lab = space("rcp-move-lab")
    move = SelfHostMoveRequest.objects.create(makerspace=lab, status=SelfHostMoveRequest.Status.REQUESTED)
    snapshot = lambda: (list(SelfHostMoveRequest.objects.values("pk", "status", "decided_at")), _audit())  # noqa: E731
    refused_everywhere("tenant_migration.selfhostmoverequest", action, [move.pk], lab, snapshot)
    move.refresh_from_db()
    assert move.status == SelfHostMoveRequest.Status.REQUESTED and move.decided_at is None


@pytest.mark.parametrize("action", ["approve_and_issue", "reject_selected"])
def test_api_key_request_actions_refuse_anonymous_member_and_space_manager(action):
    lab = space("rcp-key-lab")
    row = ApiKeyRequest.objects.create(makerspace=lab, label="rcp key")
    snapshot = lambda: (list(ApiKeyRequest.objects.values("pk", "status", "resolved_at")), _audit())  # noqa: E731
    refused_everywhere("apiclients.apikeyrequest", action, [row.pk], lab, snapshot)
    row.refresh_from_db()
    assert row.status == ApiKeyRequest.Status.PENDING
