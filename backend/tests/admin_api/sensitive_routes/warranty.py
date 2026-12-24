"""Staff routes of `warranty` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "warranty.views_documents.WarrantyDocumentCreateView.post": "money,file | permission",
    "warranty.views_documents.WarrantyDocumentPresignView.post": "file | permission",
    "warranty.views_documents.WarrantyDocumentUrlView.get": "file | permission",
    "warranty.views_report.MakerspaceWarrantyReportView.get": "person | permission",
}
