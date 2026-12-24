"""Staff routes of `machines` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "machines.service_reports_views.MakerspaceMachineServiceReportView.get": "money | unit",
    "machines.views_consumable_profiles.TypeConsumableDetailView.patch": "money | permission",
    "machines.views_consumable_profiles.TypeConsumablesView.get": "money | permission",
    "machines.views_consumable_profiles.TypeConsumablesView.post": "money | permission",
    "machines.views_job_consumables.StaffJobConsumablesView.post": "person | unit",
    "machines.views_type_setup.TypeDocumentDetailView.delete": "money,file | permission",
    "machines.views_type_setup.TypeDocumentDetailView.get": "file | permission",
    "machines.views_type_setup.TypeDocumentPresignView.post": "file | permission",
    "machines.views_type_setup.TypeDocumentsView.post": "money,file | permission",
}
