"""Member lost-and-found routes, mounted under /api/v1/member/ (decision 980)."""
from django.urls import path

from apps.makerspaces.lost_found_views import MemberItemClaimView, MemberItemListView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/lost-found", MemberItemListView.as_view(), name="member-lost-found"),
    path("makerspaces/<int:makerspace_id>/lost-found/<int:pk>/claim-request", MemberItemClaimView.as_view(),
         name="member-lost-found-claim"),
]
