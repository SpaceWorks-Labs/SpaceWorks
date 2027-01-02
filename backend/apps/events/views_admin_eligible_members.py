from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff
from apps.events.event_permissions import MANAGE_REGISTRATIONS
from apps.events.models import EventRegistration
from apps.events.serializers_admin import EventEligibleMemberSerializer
from apps.events.views_admin_event_detail import _manageable_event
from apps.makerspaces.member_search import MIN_SEARCH_LENGTH, person_search_q, search_term  # noqa: F401 (re-export)
from apps.makerspaces.member_unit_scope import narrow_memberships, narrow_user_queryset
from apps.makerspaces.models import MakerspaceMembership
from .registration_view_errors import REGISTRATION_ACTION_ERRORS


_SCOPE_ACTION = 'manage_events'


class _EligibleMemberPagination(PageNumberPagination):
    page_size = 24


class EventEligibleMemberPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = EventEligibleMemberSerializer(many=True)


class EventEligibleMemberListView(APIView):
    """The roster the staff registration picker reads.

    Hung off the EVENT rather than the makerspace, so it inherits `_manageable_event`
    and introduces no new authority question: whoever may manage this event may see who
    they can register for it. A separate makerspace-level member list would have needed
    its own permission answer, and the obvious candidates were all wrong — the
    direct-loan roster is gated on `ISSUE_DIRECT_LOAN` plus a self-checkout feature an
    events manager need not hold, and the full membership list is `MANAGE_MAKERSPACE`.

    Already-registered members are excluded: offering someone the picker can only reject
    as a duplicate is an error the interface should not have made available.

    Paginated per the list convention and searchable by `q` (decision 2143), so a large
    space never ships its whole roster to the door.
    """

    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin events'],
        summary='List members who can be registered for an event',
        operation_id='api_v1_admin_events_eligible_members_list',  # keeps the published name (2157)
        request=None,
        parameters=[
            OpenApiParameter('q', str, description='Name, e-mail or member number; at least 2 characters.'),
            OpenApiParameter('page', int),
        ],
        responses={200: EventEligibleMemberPageSerializer, **REGISTRATION_ACTION_ERRORS},
    )
    def get(self, request, pk, *args, **kwargs):
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        term = search_term(request.query_params)
        registered = EventRegistration.objects.filter(event=event, member_id__isnull=False).exclude(
            status=EventRegistration.Status.CANCELLED
        ).values_list('member_id', flat=True)
        from .organization_audience import AUDIENCE, eligible_event_accounts
        paginator = _EligibleMemberPagination()
        if event.registration_audience == AUDIENCE:
            accounts = eligible_event_accounts(event).exclude(pk__in=registered)
            if term:
                accounts = accounts.filter(person_search_q(term, '', event.makerspace_id))
            accounts = narrow_user_queryset(accounts.order_by("display_name", "pk"), request.user,
                                            event.makerspace_id, "pk", _SCOPE_ACTION)
            page = paginator.paginate_queryset(accounts, request, view=self)
            return paginator.get_paginated_response(EventEligibleMemberSerializer([
                {"member_id": user.pk, "display_name": user.display_name or user.username}
                for user in page
            ], many=True).data)
        memberships = MakerspaceMembership.objects.select_related('user').filter(person_q("user__"),
            makerspace=event.makerspace, status='active', user__is_active=True,
            user__access_status=User.AccessStatus.ACTIVE,
        ).exclude(user_id__in=registered)
        if term:
            memberships = memberships.filter(person_search_q(term, 'user__', event.makerspace_id))
        memberships = memberships.order_by('user__display_name', 'user__username', 'pk')
        # Decision 963: a unit/grouping-limited events manager is offered only members inside their scope.
        memberships = narrow_memberships(memberships, request.user, event.makerspace_id, _SCOPE_ACTION)
        page = paginator.paginate_queryset(memberships, request, view=self)
        return paginator.get_paginated_response(
            EventEligibleMemberSerializer(
                [
                    {
                        'member_id': membership.user_id,
                        'display_name': (
                            membership.user.display_name or membership.user.username
                        ),
                    }
                    for membership in page
                ],
                many=True,
            ).data
        )
