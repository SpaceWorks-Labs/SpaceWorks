"""Staff membership-pause routes, mounted under /api/v1/admin/ (decision 980)."""
from django.urls import path

from apps.makerspaces.membership_freeze_views import StaffPauseListView, StaffPauseView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/memberships/<int:pk>/pause", StaffPauseView.as_view(),
         name="admin-membership-pause"),
    path("makerspaces/<int:makerspace_id>/membership-pauses", StaffPauseListView.as_view(),
         name="admin-membership-pauses"),
]
