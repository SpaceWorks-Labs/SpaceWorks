"""Decision 960: member-facing grouping route under /api/v1/member/."""
from django.urls import path

from apps.groupings.views_member import MyGroupingsView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/my-groupings", MyGroupingsView.as_view(), name="member-my-groupings"),
]
