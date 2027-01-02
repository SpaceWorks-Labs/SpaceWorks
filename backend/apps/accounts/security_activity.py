"""Own security audit allowlist. Never serialize metadata or arbitrary audit rows."""

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.security_not_me_review import invited_staff
from apps.accounts.staff_identity import actor_ids_for, is_person
from apps.admin_api.permissions import active_user
from apps.audit.models import AuditLog
from apps.constants import PRIVATE_NO_STORE


SECURITY_ACTIONS = frozenset({
    "auth.login_succeeded", "auth.login_failed", "auth.logout", "auth.logout_all",
    "auth.password_reset_requested", "auth.device_login_succeeded",
    "account.session_revoked", "auth.refresh_rejected", "auth.not_me_used", "auth.sign_in_link_used",
    "auth.passkey_registered", "auth.passkey_renamed", "auth.passkey_removed",
    "auth.passkey_login_succeeded", "auth.passkey_login_failed",
    "auth.mfa_enabled", "auth.mfa_disabled", "auth.mfa_failed", "auth.mfa_verified",
    "auth.mfa_recovery_used", "auth.mfa_recovery_regenerated", "auth.mfa_host_recovered",
    "auth.reauthenticated", "auth.reauthentication_failed", "auth.social_identity_linked",
    "auth.social_identity_unlinked", "member.phone_verified", "member.phone_unlinked", "member.email_verified",
    "auth.email_change_requested", "auth.email_changed", "auth.email_change_undone",
    "auth.social_login_succeeded", "auth.social_login_failed", "auth.social_identity_link_failed",
    "auth.phone_login_succeeded", "auth.phone_login_failed", "auth.device_login_failed",
    "auth.device_grant_revoked", "auth.device_logout",
    "auth.hosted_idp_login", "auth.hosted_idp_linked",
    "user.password_changed", "user.password_reset_via_email", "user.password_reset",
})


def own_security_activity(actor):
    if not active_user(actor) or not is_person(actor):
        raise PermissionDenied()
    # Auth actions where this person is the actor only (their merged shells included).
    # An administrator's action, arbitrary target strings and shared/global auth
    # failures cannot select another user.
    return AuditLog.objects.filter(actor_id__in=actor_ids_for(actor), action__in=SECURITY_ACTIONS).only(
        "pk", "action", "created_at").order_by("-created_at", "-pk")


class SecurityActivitySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    action = serializers.CharField()
    created_at = serializers.DateTimeField()


class InvitedStaffSerializer(serializers.Serializer):
    makerspace_id = serializers.IntegerField()
    space = serializers.CharField()
    can_remove = serializers.BooleanField(help_text=(
        "False where the removal would be refused. With no person you may not manage staff there today: ask a manager "
        "of that space. With a person, they are a Space Manager, whom only the platform administrator removes."))
    membership_id = serializers.IntegerField(allow_null=True)
    person = serializers.CharField(allow_blank=True, help_text="Masked as on the staff list.")
    role = serializers.CharField(allow_blank=True, help_text="The roles held now.")
    invited_at = serializers.DateTimeField(allow_null=True)
    accepted_at = serializers.DateTimeField(allow_null=True)
    changed_at = serializers.DateTimeField(allow_null=True, help_text="Somebody else gave or changed the roles since.")


class SecurityActivityPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = SecurityActivitySerializer(many=True)
    invited_staff = InvitedStaffSerializer(many=True, help_text=(
        "After \"this wasn't me\": staff roles held through invitations sent from the account while it was not safe."))


class SecurityActivityError(serializers.Serializer):
    detail = serializers.CharField()


class MemberSecurityActivityView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="List my security activity", tags=["Member account"], request=None,
                   responses={200: SecurityActivityPageSerializer,
                              **{code: SecurityActivityError for code in (400, 401, 403, 429)}})
    def get(self, request):
        paginator = PageNumberPagination()
        paginator.page_size = 24
        rows = paginator.paginate_queryset(own_security_activity(request.user), request, view=self)
        response = paginator.get_paginated_response(SecurityActivitySerializer(rows, many=True).data)
        response.data["invited_staff"] = InvitedStaffSerializer(invited_staff(request.user), many=True).data
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response
