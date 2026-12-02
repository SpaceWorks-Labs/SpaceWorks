"""Staff routes of the space notice board, mounted under /api/v1/admin/."""
from django.urls import path

from apps.notifications.views_notices import StaffNoticeDetailView, StaffNoticeImageView, StaffNoticeListView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/space-notices", StaffNoticeListView.as_view(), name="admin-space-notices"),
    path("makerspaces/<int:makerspace_id>/space-notices/<int:pk>", StaffNoticeDetailView.as_view(),
         name="admin-space-notice"),
    path("makerspaces/<int:makerspace_id>/space-notices/<int:pk>/image", StaffNoticeImageView.as_view(),
         name="admin-space-notice-image"),
]
