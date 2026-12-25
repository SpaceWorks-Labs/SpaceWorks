from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.principal_guards import refuse_anonymous_requester_access_mutation
from apps.accounts.reauthentication import require_recent_reauth
from apps.accounts.staff_account_lifecycle import lock_standing, record_in_spaces, restore_standing
from apps.admin_api.permissions import (
    IsActiveStaff,
    IsActiveSuperAdmin,
    require_user_access_mutation,
)
from apps.admin_api.serializers_users import (
    ResetPasswordRequestSerializer,
    ResetPasswordResponseSerializer,
    RestrictUserSerializer,
    UserSerializer,
)
from apps.admin_api.services_user_access import reset_user_password
from apps.audit import services as audit
from apps.constants import PRIVATE_NO_STORE_HEADERS
from apps.makerspaces.whole_space_managers import refuse_suspension
from apps.openapi import RESTRICT_USER_EXAMPLE
from apps.openapi_errors import errors


class UserAccessMutationView(APIView):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method == "POST" and getattr(settings, "ADMIN_USER_ACCESS_REAUTH_REQUIRED", False):
            require_recent_reauth(request)


class RestrictUserView(UserAccessMutationView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(
        tags=["Admin users"],
        summary="Restrict or suspend a user",
        description="A changed access status queues a mandatory private security confirmation after commit. "
                    "409 `last_manager`: nobody else could change the settings of a space this person manages.",
        request=RestrictUserSerializer,
        responses={200: UserSerializer, **errors(400, 401, 403, 404, 409)},
        examples=[RESTRICT_USER_EXAMPLE],
    )
    def post(self, request, pk, *args, **kwargs):
        with lock_standing(pk) as (user, community_spaces, staff_spaces):
            require_user_access_mutation(request.user, user)
            refuse_anonymous_requester_access_mutation(user)
            serializer = RestrictUserSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            refuse_suspension(user, staff_spaces)
            previous = {"from": user.access_status, "previous_reason": user.restriction_reason}
            user.access_status = serializer.validated_data["status"]
            user.restriction_reason = serializer.validated_data["reason"]
            user.save(update_fields=["access_status", "restriction_reason"])
            audit.record(
                request.user,
                "user.access_restricted",
                target=user,
                meta={**previous, "to": user.access_status, "status": user.access_status,
                      "reason": user.restriction_reason},
            )
            record_in_spaces(request.user, user, previous["from"], *community_spaces, *staff_spaces)
            from apps.card_designs.staff_card_hooks import after_user_access_changed  # O-B4: staff cards end with access
            after_user_access_changed(request.user, user)
        return Response(UserSerializer(user, context={"request": request}).data)


class ResetUserPasswordView(UserAccessMutationView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin users"],
        summary="Reset a person's password",
        description="Requires manage_makerspace. A manager never chooses the password (400 `password`). "
        "`outcome` is `temporary_password` only for an account a manager of this space created that nobody signed "
        "in to, that has no confirmed contact and no record in another space. For everyone else it is `email_sent`: "
        "the person receives the normal reset e-mail and `temporary_password` is null. 409 "
        "`password_reset_unavailable`: no mail can be sent; the platform administrator helps.",
        request=ResetPasswordRequestSerializer,
        responses={200: ResetPasswordResponseSerializer, **errors(400, 401, 403, 404, 409)},
    )
    def post(self, request, pk, *args, **kwargs):
        result = reset_user_password(
            request.user,
            pk,
            data=request.data,
        )
        return Response(
            ResetPasswordResponseSerializer(
                {
                    "username": result.user.username,
                    "outcome": "temporary_password" if result.temporary_password else "email_sent",
                    "temporary_password": result.temporary_password,
                }
            ).data,
            headers=PRIVATE_NO_STORE_HEADERS,
        )


class RestoreUserAccessView(UserAccessMutationView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=["Admin users"], summary="Restore user access", request=None,
                   responses={200: UserSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request, pk, *args, **kwargs):
        with lock_standing(pk) as (user, community_spaces, staff_spaces):
            require_user_access_mutation(request.user, user)
            restore_standing(request.user, user, community_spaces, staff_spaces)
        return Response(UserSerializer(user, context={"request": request}).data)
