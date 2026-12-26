"""Staff routes of `devices` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "devices.views_adapter_admin_logs.AdapterAccessDecisionListView.get": "person | unit",
    "devices.views_adapter_admin_logs.AdapterUsageListView.get": "person | unit",
    "devices.views_adapter_admin_more.AdapterCredentialDetailView.delete": "person | unit",
    "devices.views_adapter_admin_more.AdapterCredentialListView.get": "person | unit",
    "devices.views_adapter_admin_more.AdapterCredentialListView.post": "person | unit",
    "devices.views_adapter_admin_more.AdapterJobCreateView.get": "person | unit",
    "devices.views_adapter_media_staff.ArtifactUrlView.get": "file | unit",
    "devices.views_adapter_media_staff.BindingArtifactListView.get": "person,file | unit",
    "devices.views_adapter_media_staff.BindingDetectionListView.get": "person,file | permission",
    "devices.views_shelf.ShelfCheckListView.get": ("person | unit",
        'Shelves belong to the whole space (963). Who checked reads "A colleague" when the reader does not know them.'),
}
