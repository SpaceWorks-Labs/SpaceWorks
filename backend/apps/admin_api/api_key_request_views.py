from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from apps.core.ascii_int import ascii_int
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.api_client_serializers import ApiKeyRequestSerializer
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.apiclients.models import ApiKeyRequest
from apps.audit import services as audit
from apps.makerspaces.models import MakerspaceMembership
from apps.core.lock_order import lock_makerspace_rows
from apps.makerspaces.servability import servable_queryset
from apps.openapi_errors import errors


@extend_schema_view(
    get=extend_schema(
        responses={200: ApiKeyRequestSerializer, **errors(400, 401, 403)}
    ),
    post=extend_schema(
        responses={
            201: ApiKeyRequestSerializer,
            **errors(400, 401, 403, 404),
        }
    ),
)
@extend_schema(
    tags=["API key requests"],
    summary="List or create API key requests",
    parameters=[OpenApiParameter("makerspace", int, OpenApiParameter.QUERY)],
)
class ApiKeyRequestListCreateView(RecentReauthenticationMixin, generics.ListCreateAPIView):
    serializer_class = ApiKeyRequestSerializer
    permission_classes = [IsActiveStaff]

    def get_queryset(self):
        queryset = (
            ApiKeyRequest.objects.select_related("makerspace", "requester")
            .filter(requester=self.request.user)
            .order_by("-created_at")
        )
        raw_makerspace = self.request.query_params.get("makerspace")
        if raw_makerspace:
            makerspace_id = ascii_int(raw_makerspace)
            # A non-integer value used to reach the ORM and 500 on the int coercion.
            if makerspace_id is None:
                raise ValidationError({"makerspace": gettext("Must be a makerspace id.")})
            queryset = queryset.filter(makerspace_id=makerspace_id)
        return queryset

    @transaction.atomic
    def perform_create(self, serializer):
        makerspace = serializer.validated_data["makerspace"]
        # Any active staff member may file a request. Issuance remains restricted
        # to the superadmin control plane, so this gate checks membership only.
        user = self.request.user
        is_superadmin = user.is_superuser or user.role == User.Role.SUPERADMIN
        is_member = MakerspaceMembership.staff_tracks.filter(
            user=user, makerspace_id=makerspace.id, status="active"
        ).exists()
        if is_superadmin and not is_member:
            require_action(user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id)
        elif not is_member:
            raise NotFound()
        makerspace = get_object_or_404(lock_makerspace_rows(
            (makerspace.pk,), role="write", no_key=True, rows=servable_queryset(),
        ))

        api_key_request = serializer.save(
            requester=user,
            status=ApiKeyRequest.Status.PENDING,
        )
        audit.record(
            user,
            "api_key_request.created",
            makerspace=makerspace,
            target=api_key_request,
            meta={"allowed_origins": api_key_request.allowed_origins},
        )
