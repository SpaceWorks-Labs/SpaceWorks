"""Event history for the member themselves and for the staff member drawer.

The member route deliberately does NOT require the membership module or a membership: an
account-only attendee (an `accounts` audience event, a collaborative or invited guest) owns
their registrations here and may read them, exactly as `member_may_see_own_charges` admits
an account-only borrower to their own debt. If a membership exists its status decides, so a
REVOKED member is refused: decision 2382 opened their own charges only, never their history.
"""

from django.core.paginator import Paginator
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.utils.urls import replace_query_param
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.space_relation_rows import hide_unless_own

from .models import EventSpeaker
from .member_history import history_for_space, registrations_for_space
from .serializers_speakers import EventHistoryPagedSerializer, EventHistorySerializer
from .speaker_history import speaking_rows
from .views_invites import ERRORS


HISTORY_PAGE_SIZE = 24
HISTORY_LISTS = ("registrations", "speaking")
PAGED_PARAMETERS = [
    OpenApiParameter("paged", str, enum=["1"], description="`1` answers each list as a standard page of 24."),
    OpenApiParameter("list", str, enum=list(HISTORY_LISTS), description="With `paged=1`: the list `page` applies to."),
    OpenApiParameter("page", int, description="With `paged=1`: the page of `list`; the other list is on page 1."),
]
HISTORY_RESPONSE = PolymorphicProxySerializer(
    component_name="EventHistoryResponse", serializers=[EventHistorySerializer, EventHistoryPagedSerializer],
    resource_type_field_name=None)


def _history(request, makerspace, user):
    """The default shape, or with `?paged=1` each list as a page (line-web-02-r3 F3)."""
    if request.query_params.get("paged") != "1":
        return EventHistorySerializer(history_for_space(makerspace, user)).data
    chosen = request.query_params.get("list", "registrations")
    if chosen not in HISTORY_LISTS:
        raise ValidationError({"list": gettext("Choose registrations or speaking.")})

    def paged(name, rows, serialize):
        page = Paginator(rows, HISTORY_PAGE_SIZE).get_page(request.query_params.get("page") if name == chosen else 1)
        url = replace_query_param(request.build_absolute_uri(), "list", name)
        return {"count": page.paginator.count, "results": [serialize(row) for row in page.object_list],
                "next": replace_query_param(url, "page", page.next_page_number()) if page.has_next() else None,
                "previous": (replace_query_param(url, "page", page.previous_page_number())
                             if page.has_previous() else None)}
    return EventHistoryPagedSerializer(history_for_space(makerspace, user, paged=paged)).data


def _owns_history(makerspace, user):
    return (registrations_for_space(makerspace, user).exists()
            or speaking_rows(user, makerspace).exists())


def member_may_see_own_event_history(user, makerspace):
    if not (user and user.is_authenticated and user.is_active and user.access_status == "active"
            and not getattr(user, "is_tenant_dump_stub", False)):
        return False
    membership = MakerspaceMembership.objects.filter(makerspace=makerspace, user=user).first()
    if membership is not None:
        return membership.status == "active"
    return _owns_history(makerspace, user)


class MemberEventHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(summary="Get my event history", tags=["Member events"], parameters=PAGED_PARAMETERS,
                   responses={200: HISTORY_RESPONSE, **ERRORS},
                   description="The caller's own registrations, attendance and speaking in this makerspace. "
                               "Account-only attendees are admitted; the membership module is not required.")
    def get(self, request, makerspace_id):
        hide_unless_own(
            request.user, makerspace_id,
            EventSpeaker.objects.filter(user=request.user, event__makerspace_id=makerspace_id))
        makerspace = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
        require_module(makerspace, "events")
        if not member_may_see_own_event_history(request.user, makerspace):
            raise PermissionDenied(gettext("No event history is available for this account here."))
        return Response(_history(request, makerspace, request.user))


class StaffMemberEventHistoryView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Get a member's event history", tags=["Admin events"], parameters=PAGED_PARAMETERS,
                   responses={200: HISTORY_RESPONSE, **ERRORS},
                   description="One person's registrations, attendance and speaking in this makerspace, for the "
                               "staff member drawer. Requires manage_events or manage_members here.")
    def get(self, request, makerspace_id, user_id):
        makerspace = get_object_or_404(Makerspace, pk=makerspace_id)
        if not (rbac.can(request.user, rbac.Action.MANAGE_EVENTS, makerspace.pk)
                or rbac.can(request.user, rbac.Action.MANAGE_MEMBERS, makerspace.pk)):
            raise PermissionDenied()
        require_module(makerspace, "events")
        from apps.makerspaces.member_unit_scope import require_user_in_scope
        # Decision 963: a unit/grouping-limited viewer gets a 404 for a person outside their scope.
        require_user_in_scope(request.user, makerspace.pk, user_id, rbac.Action.MANAGE_MEMBERS
                              if rbac.can(request.user, rbac.Action.MANAGE_MEMBERS, makerspace.pk)
                              else rbac.Action.MANAGE_EVENTS)
        from apps.accounts.models import User
        user = User.objects.filter(pk=user_id).first()
        if user is None or not (MakerspaceMembership.objects.filter(makerspace=makerspace, user=user).exists()
                                or _owns_history(makerspace, user)):
            raise NotFound(gettext("No such person in this makerspace."))
        return Response(_history(request, makerspace, user))
