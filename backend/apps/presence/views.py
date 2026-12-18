from drf_spectacular.utils import extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.models_account_profile import AccountProject
from . import services
from .models import PresencePreference
from .policy import presets, require_account, require_enabled
from .privacy import settings_for, update_preference
from .serializers import (
    PersonalPresenceSessionSerializer, PresenceCurrentSerializer, PresencePreferenceSerializer, PresenceProjectPageSerializer,
    PresenceProjectSerializer, PresenceRenewSerializer, PresenceStartSerializer,
)

from .schema import ERRORS


def public_space(request, slug):
    from .views_public import check_origin
    space = get_public_makerspace(slug)
    require_enabled(space)
    check_origin(request, space)
    return space


class MemberPresenceView(APIView):
    permission_classes = [IsAuthenticated]


class PresenceStartView(MemberPresenceView):
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "presence_start"
    @extend_schema(summary="Check in to a makerspace",
                   tags=["Presence"], request=PresenceStartSerializer, responses={201: PersonalPresenceSessionSerializer, **ERRORS})
    def post(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        serializer = PresenceStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session = services.start_session(request.user, space, **serializer.validated_data)
        return Response(PersonalPresenceSessionSerializer(session).data, status=201)


def _current_data(account, space, *, session=None):
    policy = settings_for(space)
    preference = PresencePreference.objects.filter(makerspace=space, account=account).first()
    hidden_from_screens = bool(preference and preference.hidden_from_screens)
    name_hidden = session.hide_on_display if session else bool(preference and preference.hide_on_display)
    return {
        "personal_opt_out_allowed": policy.allow_personal_opt_out,
        "names_displayed": (policy.show_names and not hidden_from_screens
                            and not (policy.allow_personal_opt_out and name_hidden)),
        **({"hidden_from_screens": True} if hidden_from_screens else {}),
    }


class PresenceCurrentView(MemberPresenceView):
    @extend_schema(summary="Get my current presence session",
                   tags=["Presence"], request=None, responses={200: PresenceCurrentSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        session = services.current_session(request.user, space)
        renewable = None if session else services.renewable_session(request.user, space)
        privacy = _current_data(request.user, space, session=session)
        return Response(PresenceCurrentSerializer({"active": bool(session), "session": session, "renewable": renewable,
            "presets": presets(space), **privacy},
            context={"hidden_from_screens": privacy.get("hidden_from_screens", False)}).data)


class PresenceEndView(MemberPresenceView):
    @extend_schema(summary="End my presence session",
                   tags=["Presence"], request=None, responses={200: PresenceCurrentSerializer, **ERRORS})
    def post(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        services.end_session(request.user, space)
        return Response({"active": False, "session": None, "renewable": None, **_current_data(request.user, space)})


class PresenceRenewView(MemberPresenceView):
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "presence_start"
    @extend_schema(summary="Renew my presence session",
                   tags=["Presence"], request=PresenceRenewSerializer, responses={200: PersonalPresenceSessionSerializer, **ERRORS})
    def post(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        serializer = PresenceRenewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = services.renew_session(request.user, space, **serializer.validated_data)
        return Response(PersonalPresenceSessionSerializer(row).data)


class PresenceProjectsView(MemberPresenceView):
    @extend_schema(summary="List my projects for check-in",
                   tags=["Presence"], request=None, responses={200: PresenceProjectPageSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        require_account(request.user, space)
        rows = AccountProject.objects.filter(profile__user=request.user).order_by("position", "pk")
        page = PageNumberPagination()
        return page.get_paginated_response(PresenceProjectSerializer(page.paginate_queryset(rows, request), many=True).data)


class PresencePreferenceView(MemberPresenceView):
    @extend_schema(summary="Get my presence display preference",
                   tags=["Presence"], responses={200: PresencePreferenceSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        require_account(request.user, space)
        row = PresencePreference.objects.filter(makerspace=space, account=request.user).first()
        return Response({"hide_on_display": bool(row and row.hide_on_display)})

    @extend_schema(summary="Update my presence display preference",
                   tags=["Presence"], request=PresencePreferenceSerializer, responses={200: PresencePreferenceSerializer, **ERRORS})
    def patch(self, request, makerspace_slug):
        space = public_space(request, makerspace_slug)
        serializer = PresencePreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = update_preference(request.user, space, **serializer.validated_data)
        return Response(PresencePreferenceSerializer(row).data)


# Preserve the existing import used by presence.urls_admin.
from .views_staff import PresenceRosterView  # noqa: E402,F401
