"""DEEP-UX-5: the staff Requests hub -- every request, application and approval waiting on the caller, one list.

The Space Manager holds every action, so sees every type; every other role sees only the types its own actions
cover (each source checks its action and its module/capability switch, and narrows rows through rbac). A caller
with no effective action in the space (a member) gets 404, the same answer as a space outside their scope.
"""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.servability import servable_queryset
from apps.operations.requests_hub import SOURCES, sources_for
from apps.operations.requests_hub.listing import ASSIGNED, MAX_PAGE, ORDERINGS, build_hub
from apps.operations.serializers_requests_hub import RequestsHubSerializer

TYPE_KEYS = [source.key for source in SOURCES]
PARAMETERS = [
    OpenApiParameter("type", str, required=False, description=f"Comma list of type keys: {', '.join(TYPE_KEYS)}."),
    OpenApiParameter("status", str, required=False, description="One of the chosen type's `statuses`."),
    OpenApiParameter("q", str, required=False, description="Search the title, the requester's name, or an id."),
    OpenApiParameter("requester", int, required=False, description="Account id of the person who asked."),
    OpenApiParameter("assigned", str, required=False, enum=list(ASSIGNED),
                     description="Only types with an assignee (`has_assignee`) can match."),
    OpenApiParameter("overdue", bool, required=False, description="Only rows past their deadline (`has_due` types)."),
    OpenApiParameter("created_after", str, required=False, description="ISO date, inclusive."),
    OpenApiParameter("created_before", str, required=False, description="ISO date, inclusive."),
    OpenApiParameter("ordering", str, required=False, enum=list(ORDERINGS), description="Default: oldest first."),
    OpenApiParameter("page", int, required=False, description=f"24 rows a page; pages beyond {MAX_PAGE} clamp."),
    OpenApiParameter("view", str, required=False, enum=["counts"],
                     description="`counts`: skip the rows (the nav badge reads `total`)."),
]


class RequestsHubView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        tags=["Dashboard"], summary="Requests hub: everything waiting for the caller's decision, across modules",
        description=("One paginated list over the types the caller's own actions cover (loan requests, membership "
                     "applications, bookings, event registrations, machine jobs, repairs, refunds and more). Each "
                     "type is gated by its module/capability and its rbac action, and its rows are narrowed through "
                     "the Auth module. Event payouts are listed in a browser session only, and travel support never for "
                     "an access token or a connected app. `types` gives per-type `pending` (unfiltered) and `matching` (filtered) "
                     "counts; `total` is the badge. Rows link to their domain page and name the inline "
                     "`quick_actions` the type's bulk-decision route accepts."),
        parameters=PARAMETERS,
        responses={200: RequestsHubSerializer, 401: OpenApiResponse(ErrorSerializer),
                   403: OpenApiResponse(ErrorSerializer), 404: OpenApiResponse(ErrorSerializer)},
    )
    def get(self, request, makerspace_id):
        space = get_object_or_404(rbac.scope_by_makerspace(request.user, servable_queryset(), makerspace_field="id"),
                                  pk=makerspace_id)
        if not rbac.effective_actions(request.user, space.pk):
            raise Http404  # members and people with no staff action here: the hub does not exist for them
        body = build_hub(request.user, space, sources_for(request, space), request.query_params)
        body["next"] = self._page_url(request, body["page"] + 1) if body["page"] * body["page_size"] < body["count"] \
            and body["page"] < MAX_PAGE else None
        body["previous"] = self._page_url(request, body["page"] - 1) if body["page"] > 1 else None
        return Response(body)

    @staticmethod
    def _page_url(request, page):
        query = request.query_params.copy()
        query["page"] = str(page)
        return request.build_absolute_uri(f"{request.path}?{query.urlencode()}")
