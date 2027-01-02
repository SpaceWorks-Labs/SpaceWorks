from django.conf import settings
from django.contrib.postgres.search import SearchVector
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny

from apps.inventory.search import SEARCH_CONFIG, apply_q
from apps.makerspaces.editions import require_public_surface
from apps.apiclients.throttling import ClientTierRateThrottle
from apps.machines.models import Machine
from apps.machines.public_filters import KIND_PARAMETER, PublicMachinePagination, filter_kind, public_kinds
from apps.machines.serializers_public_machines import PublicMachineSerializer
from apps.machines.usage_totals import annotate_machine_usage
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.guards import require_module_for_servable
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.openapi import PUBLIC_API_AUTH_PARAMETERS


@extend_schema(
    tags=['Public machines'],
    summary='List public machines',
    description='List active machines published by a public makerspace.',
    parameters=[
        *PUBLIC_API_AUTH_PARAMETERS,
        OpenApiParameter(
            name='makerspace_slug',
            type=str,
            location=OpenApiParameter.PATH,
            description='Public makerspace code or slug.',
        ),
        OpenApiParameter(
            name='q', type=str, location=OpenApiParameter.QUERY, required=False,
            description='Full-text search with typo tolerance in the name. Deployments can limit search to the public name.',
        ),
        KIND_PARAMETER,
    ],
    responses={
        200: PublicMachineSerializer(many=True),
        400: OpenApiResponse(ErrorSerializer, description="Invalid `kind` filter."),
        404: OpenApiResponse(ErrorSerializer, description="Public makerspace not found, or the machines module "
                             "is turned off (`module_disabled`)."),
        401: OpenApiResponse(ErrorSerializer, description="Invalid API credentials."),
        403: OpenApiResponse(ErrorSerializer, description="API client not authorized."),
        429: OpenApiResponse(ErrorSerializer, description="Rate limit exceeded."),
    },
)
class PublicMachineListView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'public_read'
    serializer_class = PublicMachineSerializer
    pagination_class = PublicMachinePagination

    def get_queryset(self):
        makerspace = get_public_makerspace(self.kwargs['makerspace_slug'])
        require_public_surface('machines')
        require_module_for_servable(makerspace, 'machines')
        if not makerspace.public_site_enabled:
            raise Http404
        listed = Machine.objects.select_related('machine_type').filter(
            makerspace=makerspace,
            is_public=True,
            is_active=True,
        )
        self.public_kinds = public_kinds(listed)
        queryset = annotate_machine_usage(
            filter_kind(listed, self.request).order_by('name', 'id')
        )
        query = self.request.query_params.get('q', '')
        if not query.strip():
            return queryset
        if getattr(settings, "PUBLIC_MACHINE_SEARCH_NAME_ONLY", False):
            queryset = queryset.annotate(public_search_vector=SearchVector("name", config=SEARCH_CONFIG))
            return apply_q(queryset, query, vector_field="public_search_vector")
        return apply_q(queryset, query)
