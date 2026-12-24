"""Staff routes of `boxes` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "boxes.api_views_external.ExternalQrAssignView.post": "person | permission",
    "boxes.api_views_qr.QrRebindTargetView.post": "money | permission",
    "boxes.api_views_qr.QrResolveView.post": "person | unit,window",
    "boxes.api_views_qr.QrRevokeView.post": "money | permission",
}
