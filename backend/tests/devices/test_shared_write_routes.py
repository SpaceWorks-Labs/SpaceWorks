"""unit-scope-wider-3 rounds 2 and 3: each staff write on a device, adapter or machine type is decided for unit staff.

A handler takes one of the whole-space steps (`apps.devices.shared_authority`), or stands below with the reason why
staff limited to one unit may use it. A new route is in neither and fails here. No database is used.

A route counts by its app, by "machine-type" in its path, or by a shared model (`SHARED`) it names itself or through
what it calls. `holds_space_wide` is no step: it answers a question and refuses nobody. What this table cannot see:
a route outside `api/v1/admin/` whose permission classes have no "Staff" in their names, a GET that changes something,
and a step that is reached but asked for another field only. Those stay with the reviewer of a new route.
"""
import re

import pytest
from rest_framework.views import APIView

from apps.devices import serializers_identity
from apps.machines.models_materials import MachineMaterial
from apps.makerspaces.member_unit_scope import holds_space_wide
from tests.admin_api import member_scope_walk as walk

SCOPE = "apps.makerspaces.member_unit_scope"
STEPS = {(SCOPE, "require_space_wide"), (SCOPE, "require_space_wide_any"),
         ("apps.devices.shared_authority", "require_bind_in_unit")}
#: Rows that the machines of every unit use, whatever route changes them.
SHARED = {"AdapterConfigVersion", "AdapterPose", "AdapterTypeProfile", "AdapterWebhook", "MachineMaterial",
          "MachineTypeConsumable", "MachineTypeDocument", "MachineTypeIntegration", "MachineTypeSetup",
          "MachineTypeTemplate", "MakerspaceMachineTypePolicy", "MakerspaceMachineTypePricing"}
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
}

#: What is closed to unit staff: the shared step must stay on each of them.
CLOSED = (
    "admin_api.views_machine_session_settings.MachineTypeSessionSettingsView.put",
    "admin_api.views_machine_types.MachineTypeDetailView.patch",
    "admin_api.views_machine_types.MachineTypeListCreateView.post",
    "devices.views_adapter_admin.AdapterBindingCreateView.post",
    "devices.views_adapter_admin.AdapterBindingDetailView.delete",
    "devices.views_adapter_admin_more.AdapterBindingConfigView.put",
    "devices.views_adapter_admin_more.AdapterPoseListView.delete",
    "devices.views_adapter_admin_more.AdapterPoseListView.put",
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
    "machines.views_type_setup.TypeDocumentDetailView.delete",
    "machines.views_type_setup.TypeDocumentPresignView.post",
    "machines.views_type_setup.TypeDocumentsView.post",
)


#: What an edit in ALLOWED may write. A new field is a new decision: does it reach the machines of every unit?
FIELDS = {
    "DeviceCreateSerializer": {"name", "kind", "offline_threshold_seconds"},
    "DeviceUpdateSerializer": {"name", "offline_threshold_seconds"},
}


def _names_shared(parts):
    near = {target for module, node in parts for target in walk._targets(module, node)}
    far = {target for module, name in near if ".models" not in module for target in walk._edges(module, name)}
    return any(name in SHARED and ".models" in module for module, name in near | far)


def decided(routes):
    """{handler: whether it reaches one of STEPS} for the staff write routes among `routes` that this table is about."""
    found = {}
    for path, view in routes:
        ours = view.__module__.startswith("apps.devices.") or MACHINE_TYPE.search(path)
        found.update({key: bool(STEPS & walk._walk(parts)[0]) for key, parts, _hooks in walk._handlers(view)
                      if not key.endswith(".get") and (ours or _names_shared(parts))})
    return found


def _writable(serializer):
    return {name for name, field in serializer().fields.items() if not field.read_only}


@pytest.fixture(scope="module")
def writes():
    return decided(walk._routes(walk.get_resolver()))


def test_every_write_route_is_decided_for_unit_staff(writes):
    allowed = {key for keys in ALLOWED.values() for key in keys}
    undecided = sorted(key for key, stepped in writes.items() if not stepped and key not in allowed)
    assert not undecided, (
        "Decide these write routes: a step from apps.devices.shared_authority when several units share what they "
        f"change, or an entry in ALLOWED with the reason: {undecided}")
    assert not sorted(allowed - {key for key, stepped in writes.items() if not stepped}), "renamed, removed or closed"


def test_the_closed_routes_keep_the_whole_space_step(writes):
    assert [key for key in CLOSED if not writes.get(key)] == []


@pytest.mark.parametrize("name", sorted(FIELDS))
def test_an_allowed_edit_writes_only_the_fields_it_was_allowed_for(name):
    assert _writable(getattr(serializers_identity, name)) == FIELDS[name]


class SharedRowByBareId(APIView):
    def patch(self, request, pk):
        return MachineMaterial.objects.filter(pk=pk).update(is_active=False)


class AsksOnlyForDisplay(APIView):
    def post(self, request, makerspace_id):
        return holds_space_wide(request.user, makerspace_id, ())


@pytest.mark.parametrize("path,view,handler", [
    ("api/v1/admin/things/<int:pk>", SharedRowByBareId, "SharedRowByBareId.patch"),
    ("api/v1/admin/machine-types/<int:pk>/x", AsksOnlyForDisplay, "AsksOnlyForDisplay.post"),
])
def test_a_new_hole_is_reported(path, view, handler):
    """A shared row behind a path that does not say so, and a question that refuses nobody (review F2)."""
    assert decided([(path, view)]) == {f"{__name__}.{handler}": False}
