from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.card_designs.wallet.guest import resolve_token
from apps.makerspaces.guest_pass_invites import known_to_staff
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import GuestPass
from apps.makerspaces.servability import servable_queryset
from .display import present_rows
from .policy import require_enabled
from .privacy import settings_for, update_settings
from .serializers import (
    PresenceCurrentSerializer, PresencePrivacySerializer, PresenceRosterPageSerializer, PresenceRosterSerializer,
    PresenceSessionSerializer, StaffPresenceEndSerializer, StaffPresenceStartSerializer,
)
from .services import end_session, staff_check_in
from .schema import ERRORS


def staff_space(request, makerspace_id, *, settings=False, write=False):
    """`write`: changing a whole-space setting needs whole-space authority; reading it does not (decision 2296)."""
    action = rbac.Action.MANAGE_MAKERSPACE if settings else rbac.Action.MANAGE_MEMBERS
    space = get_object_or_404(rbac.scope_by_action_or_local_staff(request.user, action, servable_queryset(), field="id"), pk=makerspace_id)
    require_enabled(space)
    require_action(request.user, action, space.pk)
    if write:
        require_space_wide(request.user, space.pk, action)
    return space


def scoped_account(space, account_id, *, present=False, pass_code=""):
    """Resolve only accounts this makerspace already knows, never any deployment account.

    Check-in needs a roster row here (member or this space's walk-in); check-out also
    accepts an account-only guest with presence here. Anything else is the same 404,
    so a numeric id cannot probe or project another tenant's people. A guest a member invited who has done nothing
    here yet needs the code on their pass (decision 2335).
    """
    # Decision 63: a staff-track row is employment, not membership; only the community row admits.
    known = (Q(makerspace_memberships__makerspace=space, makerspace_memberships__track="community")
             | Q(pk__in=known_to_staff(GuestPass.objects.filter(makerspace=space)).order_by().values("holder_id")))
    shown = resolve_token(pass_code, makerspace=space)
    if shown is not None:
        known |= Q(pk=shown.holder_id)
    if present:
        known |= Q(presence_sessions__makerspace=space)
    return get_object_or_404(get_user_model().objects.filter(known, person_q()).distinct(), pk=account_id)


class StaffPresenceView(APIView):
    permission_classes = [IsActiveStaff]


class PresenceRosterView(StaffPresenceView):
    @extend_schema(summary="List current presence for staff",
                   tags=["Presence staff"], description="Requires manage_members in this makerspace.",
                   responses={200: PresenceRosterPageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request, makerspace_id)
        rows = rbac.scope_by_action(request.user, rbac.Action.MANAGE_MEMBERS, present_rows(space))
        from apps.makerspaces.member_unit_scope import narrow_user_queryset
        rows = narrow_user_queryset(rows, request.user, space.pk, "account_id", rbac.Action.MANAGE_MEMBERS)  # decision 963
        page = PageNumberPagination()
        response = page.get_paginated_response(PresenceRosterSerializer(page.paginate_queryset(rows, request), many=True).data)
        policy = settings_for(space)
        response.data.update(personal_opt_out_allowed=policy.allow_personal_opt_out, names_displayed=policy.show_names)
        return response


class StaffPresenceStartView(StaffPresenceView):
    @extend_schema(summary="Check someone in",
                   tags=["Presence staff"], request=StaffPresenceStartSerializer, responses={201: PresenceSessionSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request, makerspace_id)
        serializer = StaffPresenceStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        account = scoped_account(space, values.pop("account_id"), pass_code=values.pop("pass_code"))
        from apps.makerspaces.member_unit_scope import require_user_in_scope
        require_user_in_scope(request.user, space.pk, account.pk, rbac.Action.MANAGE_MEMBERS)  # decision 963
        row = staff_check_in(request.user, account, space, **values)
        return Response(PresenceSessionSerializer(row).data, status=201)


class StaffPresenceEndView(StaffPresenceView):
    @extend_schema(summary="Check someone out",
                   tags=["Presence staff"], request=StaffPresenceEndSerializer, responses={200: PresenceCurrentSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request, makerspace_id)
        serializer = StaffPresenceEndSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        account = scoped_account(space, serializer.validated_data["account_id"], present=True)
        from apps.makerspaces.member_unit_scope import require_user_in_scope
        require_user_in_scope(request.user, space.pk, account.pk, rbac.Action.MANAGE_MEMBERS)  # decision 963
        end_session(account, space, actor=request.user)
        policy = settings_for(space)
        return Response({"active": False, "session": None, "personal_opt_out_allowed": policy.allow_personal_opt_out,
                         "names_displayed": policy.show_names})


class PresencePrivacyView(StaffPresenceView):
    @extend_schema(summary="Get presence privacy settings",
                   tags=["Presence staff"], responses={200: PresencePrivacySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        return Response(PresencePrivacySerializer(settings_for(staff_space(request, makerspace_id, settings=True))).data)

    @extend_schema(summary="Update presence privacy settings",
                   tags=["Presence staff"], request=PresencePrivacySerializer, responses={200: PresencePrivacySerializer, **ERRORS})
    def patch(self, request, makerspace_id):
        space = staff_space(request, makerspace_id, settings=True, write=True)
        serializer = PresencePrivacySerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(PresencePrivacySerializer(update_settings(request.user, space, serializer.validated_data)).data)
