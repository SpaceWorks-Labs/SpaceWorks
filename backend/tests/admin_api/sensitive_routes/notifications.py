"""Staff routes of `notifications` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "notifications.views_notices.StaffNoticeDetailView.delete": "person | unit",
    "notifications.views_notices.StaffNoticeDetailView.patch": "person | unit",
    "notifications.views_notices.StaffNoticeImageView.delete": "person | unit",
    "notifications.views_notices.StaffNoticeImageView.get": "file | unit",
    "notifications.views_notices.StaffNoticeImageView.post": "money,person | unit",
    "notifications.views_notices.StaffNoticeListView.get": "person | unit",
    "notifications.views_notices.StaffNoticeListView.post": "person | unit",
}
