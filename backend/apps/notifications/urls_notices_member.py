"""Member routes of the space notice board, mounted under /api/v1/member/."""
from django.urls import path

from apps.notifications.views_notices import MemberNoticeDismissView, MemberNoticeImageView, MemberNoticeListView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/space-notices", MemberNoticeListView.as_view(), name="member-space-notices"),
    path("makerspaces/<int:makerspace_id>/space-notices/<int:pk>/dismiss", MemberNoticeDismissView.as_view(),
         name="member-space-notice-dismiss"),
    path("makerspaces/<int:makerspace_id>/space-notices/<int:pk>/image", MemberNoticeImageView.as_view(),
         name="member-space-notice-image"),
]
