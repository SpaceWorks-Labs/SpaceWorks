from django.utils.translation import gettext
from django.conf import settings
from django.db.models import Case, Count, F, IntegerField, Q, Value, When
from django.contrib.postgres.search import SearchVector
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.generics import RetrieveAPIView
from rest_framework.permissions import AllowAny

from apps.apiclients.throttling import ClientTierRateThrottle
from apps.inventory.models import PublicAvailabilityMode
from apps.inventory.public_expected_back import with_expected_back
from apps.inventory.search import SEARCH_CONFIG, apply_q, clean_query
from apps.inventory.serializers import (
    PublicCategorySerializer,
    PublicMakerspaceSerializer,
    PublicProductSerializer,
)
from apps.makerspaces.models import Makerspace
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.public_site import require_public_catalogue
from apps.makerspaces.servability import servable_queryset
from apps.openapi import PUBLIC_API_AUTH_PARAMETERS


class PublicInventoryErrorSerializer(serializers.Serializer):
    detail = serializers.CharField(required=False)
    module = serializers.CharField(required=False)
    feature = serializers.CharField(required=False)
    code = serializers.CharField(required=False)


PUBLIC_INVENTORY_ERRORS = {
    400: OpenApiResponse(PublicInventoryErrorSerializer, description="Invalid request."),
    401: OpenApiResponse(PublicInventoryErrorSerializer, description="Invalid authentication credentials."),
    403: OpenApiResponse(PublicInventoryErrorSerializer, description="Public API client is not authorized."),
    404: OpenApiResponse(PublicInventoryErrorSerializer, description="Item or public makerspace not found, hidden by edition, or the public inventory module or loans feature is turned off."),
    429: OpenApiResponse(PublicInventoryErrorSerializer, description="Public read rate limit exceeded."),
}


@extend_schema(
    tags=["Public inventory"],
    summary="List public makerspaces",
    description="List makerspaces that have a public site enabled, in pages of 24.",
    parameters=PUBLIC_API_AUTH_PARAMETERS,
    responses={200: PublicMakerspaceSerializer(many=True), **PUBLIC_INVENTORY_ERRORS},
)
class PublicMakerspaceListView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"
    serializer_class = PublicMakerspaceSerializer

    def get_queryset(self):
        return servable_queryset(Makerspace.objects.filter(
            public_site_enabled=True,
        )).exclude(hidden_from_central_directory=True).order_by("name", "pk")

    def list(self, request, *args, **kwargs):
        # Offers and next_event are computed once for the page (one query
        # per area), never per row.
        from apps.inventory.public_offers import build_public_offers

        spaces = list(self.paginate_queryset(self.filter_queryset(self.get_queryset())))
        context = {**self.get_serializer_context(), "public_offers": build_public_offers(spaces)}
        return self.get_paginated_response(PublicMakerspaceSerializer(spaces, many=True, context=context).data)


@extend_schema(
    tags=["Public inventory"],
    summary="List public inventory products",
    description="List public inventory products for a public makerspace.",
    parameters=[
        *PUBLIC_API_AUTH_PARAMETERS,
        OpenApiParameter(
            name="makerspace_slug",
            type=str,
            location=OpenApiParameter.PATH,
            description="Public makerspace code (for example TSEL) or slug.",
        ),
        OpenApiParameter(
            name="q",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Full-text search over public name and description; supports \"phrases\" and -exclusions, tolerates typos in the name.",
        ),
        OpenApiParameter(
            name="category",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Filter public products by category slug.",
        ),
        OpenApiParameter(
            name="sort",
            type=str,
            location=OpenApiParameter.QUERY,
            description="Sort public products.",
            enum=["name", "most_used", "popular"],
        ),
    ],
    responses={200: PublicProductSerializer(many=True), **PUBLIC_INVENTORY_ERRORS},
)
class PublicInventoryListView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"
    serializer_class = PublicProductSerializer

    def get_queryset(self):
        makerspace = get_public_makerspace(self.kwargs["makerspace_slug"])
        require_public_catalogue(makerspace)
        from apps.groupings import eligibility  # decision 977: Who can see the public catalogue
        eligibility.require(self.request.user, makerspace, "public_inventory")
        hidden = eligibility.denied_item_ids(self.request.user, makerspace, "public_inventory")

        queryset = servable_queryset(
            makerspace.products.select_related("category", "makerspace").filter(
                is_public=True,
                is_archived=False,
                is_consumable=False,
            ).filter(Q(category__isnull=True) | Q(category__makerspace=makerspace)).exclude(pk__in=hidden),
            relation="makerspace",
        )
        queryset = with_expected_back(queryset, makerspace)
        query = clean_query(self.request.query_params.get("q"))
        if query:
            # The staff vector includes private storage locations and tracking mode.
            # Public search must not let visitors infer either through matching rows.
            queryset = queryset.annotate(
                public_search_vector=SearchVector("name", weight="A", config=SEARCH_CONFIG)
                + SearchVector("description", weight="D", config=SEARCH_CONFIG),
            )
            queryset = apply_q(queryset, query, vector_field="public_search_vector")

        category_slug = self.request.query_params.get("category", "").strip()
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)

        sort = self.request.query_params.get("sort")
        if sort == "most_used":
            metric = F("issued_quantity")
        elif sort == "popular":
            from django.db.models import OuterRef, Subquery
            from django.db.models.functions import Coalesce

            from apps.hardware_requests.models import HardwareRequestItem

            request_count = Subquery(
                HardwareRequestItem.objects.filter(product=OuterRef("pk"), request__makerspace=makerspace)
                .values("product")
                .annotate(c=Count("*"))
                .values("c"),
                output_field=IntegerField(),
            )
            metric = Coalesce(request_count, 0)
        else:
            return queryset if query and sort is None else queryset.order_by("name", "pk")
        if getattr(settings, "PUBLIC_INVENTORY_SORT_VISIBLE_ONLY", False):
            metric = Case(When(public_availability_mode=PublicAvailabilityMode.EXACT_COUNT,
                               show_public_count=True, event_only=False, then=metric),
                          default=Value(0), output_field=IntegerField())
        return queryset.annotate(public_sort_metric=metric).order_by("-public_sort_metric", "name", "pk")


@extend_schema(
    tags=["Public inventory"],
    summary="List public inventory categories",
    description="List categories containing public products, in pages of 24.",
    parameters=PUBLIC_API_AUTH_PARAMETERS,
    responses={200: PublicCategorySerializer(many=True), **PUBLIC_INVENTORY_ERRORS},
)
class PublicCategoryListView(ListAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"
    serializer_class = PublicCategorySerializer

    def get_queryset(self):
        makerspace = get_public_makerspace(self.kwargs["makerspace_slug"])
        require_public_catalogue(makerspace)
        from apps.groupings import eligibility

        eligibility.require(self.request.user, makerspace, "public_inventory")
        hidden = eligibility.denied_item_ids(self.request.user, makerspace, "public_inventory")
        return (
            makerspace.categories.annotate(
                product_count=Count(
                    "products",
                    filter=Q(products__is_public=True, products__is_archived=False, products__is_consumable=False,
                             products__makerspace=makerspace) & ~Q(products__pk__in=hidden),
                )
            )
            .filter(product_count__gt=0)
            .order_by("display_order", "name", "pk")
        )


@extend_schema(
    tags=["Public inventory"],
    summary="Get public inventory product detail",
    description="Read-only public catalogue detail. Private, archived and cross-space items share the same not-found response.",
    parameters=PUBLIC_API_AUTH_PARAMETERS,
    request=None,
    responses={
        200: PublicProductSerializer,
        **PUBLIC_INVENTORY_ERRORS,
    },
)
class PublicInventoryDetailView(RetrieveAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"
    serializer_class = PublicProductSerializer

    def get_object(self):
        try:
            return super().get_object()
        except Http404 as exc:
            raise NotFound(gettext("Item not found.")) from exc

    def get_queryset(self):
        makerspace = get_public_makerspace(self.kwargs["makerspace_slug"])
        # Hidden sites and missing tenants must have the same public detail response,
        # regardless of whether a module gate is also disabled.
        if not makerspace.public_site_enabled or not makerspace.public_inventory_enabled:
            raise Http404
        require_public_catalogue(makerspace)
        from apps.groupings import eligibility  # decision 977
        eligibility.require(self.request.user, makerspace, "public_inventory")
        hidden = eligibility.denied_item_ids(self.request.user, makerspace, "public_inventory")
        return servable_queryset(
            makerspace.products.select_related("category", "makerspace").filter(
                is_public=True,
                is_archived=False,
                is_consumable=False,
            ).filter(Q(category__isnull=True) | Q(category__makerspace=makerspace)).exclude(pk__in=hidden),
            relation="makerspace",
        ).order_by("name")
