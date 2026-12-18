"""Member and public routes of the release-2 membership lifecycle (lane L4)."""
from django.urls import path

from apps.makerspaces.views_membership_member_l4 import (
    MemberConsentView, MemberErasureRequestView, MemberErasureWithdrawView, MemberHistoryView,
    MemberRefundSuggestionView,
)
from apps.makerspaces.views_admission_changes import MemberJoinPhotoView, MemberRequestResubmitView
from apps.makerspaces.views_admission_form import MemberAdmissionFormView  # decision 975
from apps.makerspaces.views_application_files import (  # decision 989
    MemberApplicationFileCompleteView, MemberApplicationFileLinkView, MemberApplicationFilePresignView,
    MemberApplicationFileView,
)
from apps.makerspaces.views_public_plans import PublicInviteLinkView, PublicPlanDetailView, PublicPlanListView

_MEMBER = "member/makerspaces/<int:makerspace_id>"

urlpatterns = [
    path(f"{_MEMBER}/consents", MemberConsentView.as_view(), name="member-membership-consents"),
    path(f"{_MEMBER}/erasure-requests", MemberErasureRequestView.as_view(), name="member-erasure-requests"),
    path(f"{_MEMBER}/erasure-requests/<int:request_id>/withdraw", MemberErasureWithdrawView.as_view(),
         name="member-erasure-request-withdraw"),
    path(f"{_MEMBER}/membership-history", MemberHistoryView.as_view(), name="member-membership-history"),
    path(f"{_MEMBER}/payments/<int:payment_id>/refund-suggestion", MemberRefundSuggestionView.as_view(),
         name="member-refund-suggestion"),
    # Parity O-B2: the applicant's single resubmission and the join-form photo upload.
    path("memberships/requests/<int:pk>", MemberRequestResubmitView.as_view(), name="membership-request-resubmit"),
    path(f"{_MEMBER}/admission/photo", MemberJoinPhotoView.as_view(), name="member-admission-photo"),
    path(f"{_MEMBER}/admission/form", MemberAdmissionFormView.as_view(), name="member-admission-form"),
    path(f"{_MEMBER}/admission/files", MemberApplicationFilePresignView.as_view(), name="member-admission-file-presign"),
    path(f"{_MEMBER}/admission/files/<int:asset_id>", MemberApplicationFileView.as_view(), name="member-admission-file"),
    path(f"{_MEMBER}/admission/files/complete", MemberApplicationFileCompleteView.as_view(),
         name="member-admission-file-complete"),
    path(f"{_MEMBER}/admission/files/<int:asset_id>/link", MemberApplicationFileLinkView.as_view(),
         name="member-admission-file-link"),
    path("public/<slug:makerspace_slug>/membership-plans", PublicPlanListView.as_view(), name="public-membership-plans"),
    path("public/<slug:makerspace_slug>/membership-plans/<slug:plan_slug>", PublicPlanDetailView.as_view(),
         name="public-membership-plan-detail"),
    path("public/<slug:makerspace_slug>/membership-invites/<str:code>", PublicInviteLinkView.as_view(),
         name="public-membership-invite"),
]
