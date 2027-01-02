from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.views import APIView

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.bare_lookup import get_or_bare_404
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.bookings import booking_authority, booking_permissions
from apps.bookings.models import BookableSpace
from apps.inventory.equipment_picker import RequestableProductPage, product_page
from apps.inventory.equipment_public_kits import PublicKitPage, kit_page
from apps.makerspaces.guards import require_feature, require_module


class BookingEquipmentProductsView(APIView):
    authentication_classes = [SpaceWorksJWTAuthentication]
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="List equipment available to request for a booking",
        parameters=[OpenApiParameter("page", int, OpenApiParameter.QUERY, description="One-based page number.")],
        responses={200: RequestableProductPage, 401: OpenApiResponse(description="Authentication required."),
                   403: OpenApiResponse(description="Staff or origin authority required."),
                   404: OpenApiResponse(description="Target, module, feature or page unavailable.")},
    )
    def get(self, request, makerspace_id, space_id):
        space = get_or_bare_404(BookableSpace.objects.select_related("makerspace"),
                                  pk=space_id, makerspace_id=makerspace_id)
        if not space.is_active:
            raise NotFound()
        if not booking_authority.can(request.user, space, booking_permissions.MANAGE_RESERVATIONS):
            # 593(1)/733: staff standing is 403 (the module's 404 answers first, 673); no standing is 404.
            deny_local(request.user, space.makerspace_id, before=lambda _id: require_module(space.makerspace, "bookings"))
        require_module(space.makerspace, "bookings")
        require_module(space.makerspace, "request_workflow")
        require_feature(space.makerspace, "loans.enabled")
        return product_page(request, space.makerspace)


class BookingEquipmentKitsView(APIView):
    authentication_classes = [SpaceWorksJWTAuthentication]
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="List equipment kits available for a booking",
        parameters=[OpenApiParameter("page", int, OpenApiParameter.QUERY, description="One-based page number.")],
        responses={200: PublicKitPage, 401: OpenApiResponse(description="Authentication required."),
                   403: OpenApiResponse(description="Staff or origin authority required."),
                   404: OpenApiResponse(description="Target, module, feature or page unavailable.")},
    )
    def get(self, request, makerspace_id, space_id):
        space = get_or_bare_404(BookableSpace.objects.select_related("makerspace"),
                                  pk=space_id, makerspace_id=makerspace_id)
        if not space.is_active or not booking_authority.can(request.user, space, booking_permissions.MANAGE_RESERVATIONS):
            from apps.accounts.tenant_refusal import has_staff_standing
            if space.is_active and has_staff_standing(request.user, space.makerspace_id):
                # 593: standing without the authority is 403, but the module's 404 answers first (673).
                require_module(space.makerspace, "bookings")
                raise PermissionDenied()
            raise NotFound()
        require_module(space.makerspace, "bookings")
        return kit_page(request, space.makerspace, allow_event_only=False)
