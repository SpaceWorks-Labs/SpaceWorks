"""Staff routes of `data_export` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "data_export.views.DataExportDownloadUrlView.post": ("money,file | unit,window",
        "The file states what people were paid, so only a full browser session gets the link (decision 2462)."),
    "data_export.views.DataExportListCreateView.post": "person,file | unit,window",
}
