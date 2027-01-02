"""Staff routes of `machines` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "machines.service_reports_views.MakerspaceMachineServiceReportView.get": "money | unit",
    "machines.views_consumable_profiles.TypeConsumableDetailView.patch": ("money | unit",
        'Settings of a machine type count for every unit: a unit-limited member of staff is refused.'),
    "machines.views_consumable_profiles.TypeConsumablesView.get": "money | permission",
    "machines.views_consumable_profiles.TypeConsumablesView.post": ("money | unit",
        'Settings of a machine type count for every unit: a unit-limited member of staff is refused.'),
    "machines.views_job_consumables.StaffJobConsumablesView.post": "person | unit",
    "machines.views_type_setup.TypeDocumentDetailView.delete": ("money,file | unit",
        'Files of a machine type count for every unit: a unit-limited member of staff is refused.'),
    "machines.views_type_setup.TypeDocumentDetailView.get": "file | permission",
    "machines.views_type_setup.TypeDocumentPresignView.post": ("file | unit",
        'Files of a machine type count for every unit: a unit-limited member of staff is refused.'),
    "machines.views_type_setup.TypeDocumentsView.post": ("money,file | unit",
        'Files of a machine type count for every unit: a unit-limited member of staff is refused.'),
}
