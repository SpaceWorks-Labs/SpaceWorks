from collections.abc import Mapping

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.inventory.search import apply_q
from apps.apiclients.throttling import ClientTierRateThrottle
from apps.events import services
from apps.events.exceptions import DuplicateRegistration
from apps.events.models import Event, EventRegistration
from apps.events.organizer_models import EventOrganizer
from apps.events.serializers_public import (
    PublicEventRegistrationInputSerializer,
    PublicEventRegistrationResponseSerializer,
    PublicEventSerializer,
)
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.lookup import get_public_makerspace
from .public_ticket_queries import with_public_tickets, ticket_membership_ids


LOOSE_ERROR_SCHEMA = {'type': 'object', 'additionalProperties': {}}

PUBLIC_EVENT_ERRORS = {
    400: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Invalid request.'),
    404: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Event not found.'),
    429: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Rate limit exceeded.'),
}
PUBLIC_EVENT_REGISTRATION_ERRORS = {
    **PUBLIC_EVENT_ERRORS,
    401: OpenApiResponse(ErrorSerializer, description='Authentication is required.'),
    403: OpenApiResponse(ErrorSerializer, description='An active authenticated account is required; member audiences also require active membership and the current waiver.'),
    409: OpenApiResponse(ErrorSerializer, description='Event state conflict or cancelled paid registration cannot be reused.'),
}


from .website_visibility import listed_events as _listed_events, public_events as _public_events


class PublicEventListView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'public_read'

    @extend_schema(
        tags=['Public events'],
        auth=[],
        request=None,
        parameters=[
            OpenApiParameter(name="category", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(name="tag", type=str, location=OpenApiParameter.QUERY),
            OpenApiParameter(
                name='q', type=str, location=OpenApiParameter.QUERY, required=False,
                description='Full-text search over title, location and description; supports "phrases" and -exclusions, tolerates typos in the title.',
            ),
        ],
        responses={200: PublicEventSerializer(many=True), **PUBLIC_EVENT_ERRORS},
    )
    def get(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, 'events')
        events = (
            _listed_events(makerspace)
            .select_related('series', 'category', 'makerspace__payment_settings')
            .prefetch_related(
                Prefetch(
                    'organizers',
                    queryset=EventOrganizer.objects.select_related('organization'),
                )
            )
            .annotate(
                confirmed_count=Count(
                    'registrations',
                    filter=Q(registrations__is_crew=False,
                        registrations__status__in=(
                            EventRegistration.Status.REGISTERED,
                            EventRegistration.Status.ATTENDED,
                        )
                    ),
                )
            )
            .order_by('starts_at', 'id')
        )
        category = request.query_params.get('category', '')
        tag = request.query_params.get('tag', '')
        if category:
            events = events.filter(category__slug=category)
        if tag:
            events = events.filter(tags__contains=[tag])
        query = request.query_params.get('q', '')
        if query.strip():
            events = apply_q(events, query, label_field='title')
        events = list(with_public_tickets(events))
        return Response(PublicEventSerializer(events, many=True, context={
            "request": request, "ticket_membership_ids": ticket_membership_ids(request.user, events),
            "omit_website": True,
        }).data)


def project_registration(registration, *, request):
    """R26-3: the member's own registration (private answers) is projected inside its own
    fresh, owner-bound read admission - never the registration command's grant."""
    from .answer_derivations.subjects import binding_for
    from .contracts.subjects import SubjectKind
    from .registration_access import require_registration_access
    from .services_write_boundary import read_boundary

    def standing(fresh):
        require_registration_access(fresh, request.user)
        get_object_or_404(EventRegistration.objects.only("pk"), pk=registration.pk, event=fresh, member=request.user)
    with read_boundary(registration.event, actor=request.user, command="views_public.project_registration",
                       revalidate=standing, context={"subject": binding_for(registration, SubjectKind.REGISTRATION)}):
        return PublicEventRegistrationResponseSerializer(registration).data


class PublicEventRegistrationView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'event_register'

    @extend_schema(
        tags=['Public events'],
        request=PublicEventRegistrationInputSerializer,
        description="Invite-only admission accepts a code or a matching verified account email. Code-free unverified admission returns email_verification_required; all normal admission, capacity and waiver rules apply.",
        responses={
            201: PublicEventRegistrationResponseSerializer,
            **PUBLIC_EVENT_REGISTRATION_ERRORS,
        },
    )
    def post(self, request, makerspace_slug, public_token):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, 'events')
        event = get_object_or_404(
            _public_events(makerspace),
            public_token=public_token,
        )
        # Audience eligibility is shared with staff and collaborative registration.
        # Registration plans future attendance; QR check-in establishes attendance.
        from .registration_access import require_registration_access
        require_registration_access(event, request.user)

        data = request.data
        website = data.get('website') if isinstance(data, Mapping) else None
        if website and str(website).strip():
            return Response(
                {'status': EventRegistration.Status.REGISTERED},
                status=status.HTTP_201_CREATED,
            )

        serializer = PublicEventRegistrationInputSerializer(
            data=request.data,
            context={'event': event, 'request': request},
        )
        serializer.is_valid(raise_exception=True)
        registration_data = dict(serializer.validated_data)
        from apps.payments.pricing.submit_guard import check_submitted_digest  # L15 (A8): 409 price_changed
        from apps.events.models import EventTicketType
        ticket = EventTicketType.objects.filter(event=event, pk=registration_data.get("ticket_type_id")).first()
        check_submitted_digest(request, event.makerspace, "events", event, {"ticket": ticket})
        if 'form_payload' not in registration_data:
            registration_data['custom_answers'] = request.data.get('custom_answers')
        try:
            registration = services.register(
                event,
                member=request.user,
                actor=request.user, repair_duplicate=True,
                **registration_data,
            )
        except DuplicateRegistration as exc:
            return Response(
                {'status': exc.fresh_status},
                status=status.HTTP_201_CREATED,
            )
        return Response(project_registration(registration, request=request), status=status.HTTP_201_CREATED)
