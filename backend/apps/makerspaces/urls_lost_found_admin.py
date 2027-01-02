"""Staff lost-and-found routes, mounted under /api/v1/admin/ (decision 980)."""
from django.urls import path

from apps.makerspaces.lost_found_views import (
    StaffItemClaimView, StaffItemDeclineClaimView, StaffItemDetailView, StaffItemDisposeView, StaffItemListView,
)

_SPACE = "makerspaces/<int:makerspace_id>/lost-found"

urlpatterns = [
    path(_SPACE, StaffItemListView.as_view(), name="admin-lost-found"),
    path(f"{_SPACE}/<int:pk>", StaffItemDetailView.as_view(), name="admin-lost-found-item"),
    path(f"{_SPACE}/<int:pk>/claim", StaffItemClaimView.as_view(), name="admin-lost-found-claim"),
    path(f"{_SPACE}/<int:pk>/claim/decline", StaffItemDeclineClaimView.as_view(), name="admin-lost-found-claim-decline"),
    path(f"{_SPACE}/<int:pk>/dispose", StaffItemDisposeView.as_view(), name="admin-lost-found-dispose"),
]
