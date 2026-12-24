"""Staff routes of `data_export` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "data_export.views.DataExportDownloadUrlView.post": "file | unit,window",
    "data_export.views.DataExportListCreateView.post": "person,file | unit,window",
}
