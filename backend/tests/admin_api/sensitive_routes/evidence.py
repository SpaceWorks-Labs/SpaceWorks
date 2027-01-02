"""Staff routes of `evidence` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "evidence.views.EvidenceDetailView": ("money,person,file | unit",
        'A photo of a direct loan outside the unit is missing (404), and an unused photo opens only for its uploader. Reviewed loans follow the area role. Finance receipts never open here, and each view is audited.'),
    "evidence.views.EvidenceUploadUrlView.post": "money,person,file | permission",
    "evidence.views_retention.EvidenceRetentionPreviewView.post": "money | permission",
}
