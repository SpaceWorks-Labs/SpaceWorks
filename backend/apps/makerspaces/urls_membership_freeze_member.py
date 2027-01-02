"""The member's own membership-pause route, mounted under /api/v1/member/ (decision 980)."""
from django.urls import path

from apps.makerspaces.membership_freeze_views import MemberPauseView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/membership-pause", MemberPauseView.as_view(),
         name="member-membership-pause"),
]
