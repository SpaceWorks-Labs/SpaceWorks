"""Staff routes of `evidence` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "evidence.views.EvidenceDetailView": "money,file | permission",
    "evidence.views.EvidenceUploadUrlView.post": "money,person,file | permission",
    "evidence.views_retention.EvidenceRetentionPreviewView.post": "money | permission",
}
