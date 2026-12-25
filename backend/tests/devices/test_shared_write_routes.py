"""unit-scope-wider-3 round 2: every staff write on a device, an adapter or a machine type is decided for unit staff.

A handler takes one of the whole-space steps (`apps.devices.shared_authority`), or stands below with the reason why
staff limited to one unit may use it. A new route is in neither and fails here. No database is used.
"""
import re

import pytest

from tests.admin_api import member_scope_walk as walk

SCOPE = "apps.makerspaces.member_unit_scope"
STEPS = {(SCOPE, "require_space_wide"), (SCOPE, "require_space_wide_any"), (SCOPE, "holds_space_wide"),
         ("apps.devices.shared_authority", "require_bind_in_unit")}
MACHINE_TYPE = re.compile("machine[-_]type")

ALLOWED = {
    "work on one machine: a command, a job, its result or a look; the machine's own scope and the member's unit decide": (
        "devices.views_adapter_admin.AdapterBindingCommandView.post",
        "devices.views_adapter_admin_more.AdapterAimView.post",
        "devices.views_adapter_admin_more.AdapterIndicateView.post",
        "devices.views_adapter_admin_more.AdapterJobCreateView.post",
        "devices.views_adapter_admin_more.AdapterJogView.post",
        "devices.views_adapter_admin_more.AdapterWatchCreateView.post",
        "devices.views_adapter_admin_more.AdapterWatchDetailView.delete",
        "devices.views_adapter_admin_more.AdapterWatchSnapshotView.post",
        "devices.views_adapter_media_staff.BindingLogBundleView.post",
        "devices.views_printers.PrinterJobApplyView.post",
        "devices.views_printers.PrinterJobListView.post",
    ),
    "one member's card or PIN, narrowed by that member's unit": (
        "devices.views_adapter_admin_more.AdapterCredentialDetailView.delete",
        "devices.views_adapter_admin_more.AdapterCredentialListView.post",
    ),
    "a new device serves nobody yet, and an edit changes only its name and its offline alarm": (
        "devices.views_identity.DeviceDetailView.patch",
        "devices.views_identity.DeviceListCreateView.post",
    ),
    "labels and shelves: a print, a light or a count, which changes no setting (label printers stay open, 2325)": (
        "devices.views_labels.LabelCommandListView.post",
        "devices.views_shelf.ShelfCheckListView.post",
        "devices.views_shelf.ShelfClearView.post",
        "devices.views_shelf.ShelfCoverageView.post",
        "devices.views_shelf.ShelfShowView.post",
    ),
    "reported as a lead in unit-scope-wider-3-r2, not cleared: the definition, documents, session limit or saved "
    "positions that several units may share": (
        "admin_api.views_machine_session_settings.MachineTypeSessionSettingsView.put",
        "admin_api.views_machine_types.MachineTypeDetailView.patch",
        "admin_api.views_machine_types.MachineTypeListCreateView.post",
        "devices.views_adapter_admin_more.AdapterPoseListView.delete",
        "devices.views_adapter_admin_more.AdapterPoseListView.put",
        "machines.views_type_setup.TypeDocumentDetailView.delete",
        "machines.views_type_setup.TypeDocumentPresignView.post",
        "machines.views_type_setup.TypeDocumentsView.post",
    ),
}

#: What this lane closed: the shared step must stay on each of them.
CLOSED = (
    "devices.views_adapter_admin.AdapterBindingCreateView.post",
    "devices.views_adapter_admin.AdapterBindingDetailView.delete",
    "devices.views_adapter_admin_more.AdapterBindingConfigView.put",
    "devices.views_adapter_media_staff.AdapterConfigVersionsView.post",
    "devices.views_adapter_push.AdapterTypeProfileView.put",
    "devices.views_adapter_push.AdapterWebhookRotateView.post",
    "devices.views_adapter_push.AdapterWebhookView.delete",
    "devices.views_adapter_push.AdapterWebhookView.put",
    "devices.views_identity.DeviceEnrollmentCreateView.post",
    "devices.views_identity.DeviceRevokeView.post",
    "devices.views_integrations.TypeIntegrationDetailView.delete",
    "devices.views_integrations.TypeIntegrationDetailView.patch",
    "devices.views_integrations.TypeIntegrationListView.post",
    "devices.views_printers.PrinterBindingDetailView.delete",
    "devices.views_printers.PrinterBindingDetailView.patch",
    "devices.views_printers.PrinterBindingListView.post",
)


@pytest.fixture(scope="module")
def writes():
    """{handler: whether it reaches one of STEPS} for every staff write route of the three kinds."""
    found = {}
    for path, view in walk._routes(walk.get_resolver()):
        if view.__module__.startswith("apps.devices.") or MACHINE_TYPE.search(path):
            found.update({key: bool(STEPS & walk._walk(parts)[0]) for key, parts, _hooks in walk._handlers(view)
                          if not key.endswith(".get")})
    return found


def test_every_write_route_is_decided_for_unit_staff(writes):
    allowed = {key for keys in ALLOWED.values() for key in keys}
    undecided = sorted(key for key, stepped in writes.items() if not stepped and key not in allowed)
    assert not undecided, (
        "Decide these write routes: a step from apps.devices.shared_authority when several units share what they "
        f"change, or an entry in ALLOWED with the reason: {undecided}")
    assert not sorted(allowed - {key for key, stepped in writes.items() if not stepped}), "renamed, removed or closed"


def test_the_closed_routes_keep_the_whole_space_step(writes):
    assert [key for key in CLOSED if not writes.get(key)] == []
