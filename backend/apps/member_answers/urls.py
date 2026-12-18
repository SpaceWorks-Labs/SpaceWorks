"""Decision 960 / join package: member route under /api/v1/member/."""
from django.urls import path

from apps.member_answers.views import MemberDetailsView

urlpatterns = [
    path("makerspaces/<int:makerspace_id>/details", MemberDetailsView.as_view(), name="member-details"),
]
