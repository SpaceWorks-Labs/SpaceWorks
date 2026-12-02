from django.urls import path
from apps.data_export.urls_subject import urlpatterns as subject_export_patterns
from apps.accounts.views_self_service import AccountProfileView, AccountSessionListView, AccountSessionDetailView
from apps.makerspaces.views_self_service import MemberAccountMembershipView, MemberCancelRenewalView, MemberLeaveView
from apps.makerspaces.views_renewal_self_service import MemberRenewalPhotoPresignView, MemberRenewalView

from apps.makerspaces.config_views import PublicConfigView
from apps.makerspaces.views_admission import (
    PublicAdmissionView, MemberAdmissionView, MemberAdmissionExportView,
    MemberAdmissionCancelView, MemberAdmissionVouchView,
)
from apps.makerspaces.views import BootstrapView
from apps.makerspaces.views_membership_invitations import InvitationClaimView, InvitationDiscoveryView
from apps.makerspaces.views_memberships import (
    MemberWaiverAcceptView, MemberWaiverView, MyMembershipsView,
    PublicMembershipRequestView,
)
from apps.makerspaces.views_invitation_requests import PublicInvitationRequestView
from apps.makerspaces.views_member_referrals import MemberReferralView
from apps.makerspaces.member_verification_views import MemberVerificationView
from apps.makerspaces.member_activity_views import MemberActivityView
from apps.makerspaces.member_allowances_views import MemberAllowancesView
from apps.makerspaces.member_usage_views import MemberUsageView
from apps.makerspaces.member_card_views import (
    MemberCardOwnView,
    MemberCardPhotoView,
    MemberCardPreviewView,
)
from apps.makerspaces.profile_views import (
    MemberDirectoryDetailView,
    MemberDirectoryView,
)
from apps.makerspaces.profile_legacy_aliases import LegacyProfileImageView, LegacyProfileView
from .profile_contract_urls import urlpatterns as profile_contract_patterns
from .urls_membership_l4 import urlpatterns as membership_l4_patterns
from .urls_guest_passes import urlpatterns as guest_pass_patterns
from .urls_community import urlpatterns as community_patterns
from .showcase_urls import member_patterns as showcase_member_patterns
from apps.makerspaces.views_member_units_public import PublicMemberUnitsView

urlpatterns = [
    *profile_contract_patterns,
    *showcase_member_patterns,
    *subject_export_patterns,
    path("member/makerspaces/<int:makerspace_id>/account/profile", AccountProfileView.as_view(), name="member-account-profile"),
    path("member/makerspaces/<int:makerspace_id>/account/sessions", AccountSessionListView.as_view(), name="member-account-sessions"),
    path("member/makerspaces/<int:makerspace_id>/account/sessions/<str:session_id>", AccountSessionDetailView.as_view(), name="member-account-session-detail"),
    path("member/makerspaces/<int:makerspace_id>/account/membership", MemberAccountMembershipView.as_view(), name="member-account-membership"),
    path("member/makerspaces/<int:makerspace_id>/account/cancel", MemberCancelRenewalView.as_view(), name="member-account-cancel"),
    path("member/makerspaces/<int:makerspace_id>/account/leave", MemberLeaveView.as_view(), name="member-account-leave"),
    path("member/makerspaces/<int:makerspace_id>/account/renewal", MemberRenewalView.as_view(), name="member-account-renewal"),
    path("member/makerspaces/<int:makerspace_id>/account/renewal/photo", MemberRenewalPhotoPresignView.as_view(), name="member-account-renewal-photo"),
    path("public/<slug:makerspace_slug>/membership-admission", PublicAdmissionView.as_view(), name="public-membership-admission"),
    path("member/makerspaces/<int:makerspace_id>/admission", MemberAdmissionView.as_view(), name="member-admission"),
    path("member/makerspaces/<int:makerspace_id>/admission/export", MemberAdmissionExportView.as_view(), name="member-admission-export"),
    path("member/makerspaces/<int:makerspace_id>/admission/<int:request_id>/cancel", MemberAdmissionCancelView.as_view(), name="member-admission-cancel"),
    path("member/makerspaces/<int:makerspace_id>/admission/<int:request_id>/vouch", MemberAdmissionVouchView.as_view(), name="member-admission-vouch"),
    path("bootstrap", BootstrapView.as_view(), name="tenant-bootstrap"),
    path("config", PublicConfigView.as_view(), name="public-config"),
    path("public/<slug:makerspace_slug>/membership-requests", PublicMembershipRequestView.as_view(), name="public-membership-request"),
    path("public/<slug:makerspace_slug>/member-units", PublicMemberUnitsView.as_view(), name="public-member-units"),
    path("public/<slug:makerspace_slug>/invitation-requests", PublicInvitationRequestView.as_view(), name="public-invitation-request"),
    path("memberships/me", MyMembershipsView.as_view(), name="my-memberships"),
    path("memberships/invitations", InvitationDiscoveryView.as_view(), name="membership-invitations"),
    path("memberships/invitations/<int:pk>/claim", InvitationClaimView.as_view(), name="membership-invitation-claim"),
    path("memberships/<int:pk>/accept-invitation", InvitationClaimView.as_view(), name="membership-invitation-claim-legacy"),
    path("member/makerspaces/<int:makerspace_id>/waiver", MemberWaiverView.as_view(), name="member-waiver"),
    path("member/makerspaces/<int:makerspace_id>/waiver/accept", MemberWaiverAcceptView.as_view(), name="member-waiver-accept"),
    path("member/makerspaces/<int:makerspace_id>/activity", MemberActivityView.as_view(), name="member-activity"),
    path("member/makerspaces/<int:makerspace_id>/my-usage", MemberUsageView.as_view(), name="member-my-usage"),
    path("member/makerspaces/<int:makerspace_id>/allowances", MemberAllowancesView.as_view(), name="member-allowances"),
    # The member check-in QR route is deliberately NOT here: it is an events surface and
    # must be withdrawn by an events tombstone, so it lives in `apps/events/urls_member.py`
    # and is spliced in by `config.urls.separable`. Declared here it would keep resolving,
    # and stay in the OpenAPI schema, on a deployment that ships no events app.
    path("member/makerspaces/<int:makerspace_id>/referrals", MemberReferralView.as_view(), name="member-referrals"),
    path("member/makerspaces/<int:makerspace_id>/verification", MemberVerificationView.as_view(), name="member-verification"),
    path("member/makerspaces/<int:makerspace_id>/profile", LegacyProfileView.as_view(), name="member-profile"),
    path("member/makerspaces/<int:makerspace_id>/profile/image", LegacyProfileImageView.as_view(), name="member-profile-image"),
    path("member/makerspaces/<int:makerspace_id>/member-card", MemberCardOwnView.as_view(), name="member-card"),
    path("member/makerspaces/<int:makerspace_id>/member-card/photo", MemberCardPhotoView.as_view(), name="member-card-photo"),
    path("member/makerspaces/<int:makerspace_id>/member-card/preview.pdf", MemberCardPreviewView.as_view(), name="member-card-preview"),
    path("member/makerspaces/<int:makerspace_id>/directory", MemberDirectoryView.as_view(), name="member-directory"),
    path(
        "member/makerspaces/<int:makerspace_id>/directory/<int:membership_id>",
        MemberDirectoryDetailView.as_view(),
        name="member-directory-detail",
    ),
]
urlpatterns += membership_l4_patterns
urlpatterns += guest_pass_patterns
urlpatterns += community_patterns
