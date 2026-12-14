from django.shortcuts import get_object_or_404
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff, IsActiveSuperAdmin, gate_local_action
from apps.admin_api import settings_audit
from apps.admin_api.serializers_theme import MAKERSPACE_WRITE_ERRORS
from apps.admin_api.serializers_makerspaces import (
    MakerspaceSerializer,
    MakerspaceSwitcherSerializer,
    ReturnPolicySerializer,
)
from apps.admin_api.views_makerspace_images import (
    MakerspaceCoverImageView,
    MakerspaceLogoImageView,
)
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.capability_audit import record_features_changed
from apps.makerspaces.domain_audit import record_domain_change
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.servability import servable_queryset
from apps.openapi_errors import errors


_INVALID = MAKERSPACE_WRITE_ERRORS[400]
_NOT_FOUND = OpenApiResponse(
    description=(
        "Makerspace not found, archived, not active, hidden from superadmins, or outside "
        "the actor's scope for this method."
    )
)


@extend_schema_view(
    get=extend_schema(
        tags=["Admin makerspaces"],
        summary="List makerspaces the actor has a staff surface in",
        responses={
            200: MakerspaceSerializer(many=True),
            403: OpenApiResponse(description="Not an active account, or outside this origin's scope."),
        },
    ),
    post=extend_schema(
        tags=["Admin makerspaces"],
        summary="Create a makerspace (superadmin only)",
        description=(
            "Exactly one write-only organization_id (existing active owner organization) or "
            "organization_name (new owner organization) is required; both are refused on update. "
            "Owner assignment and makerspace creation are atomic. Optional install_profile_id "
            "applies a saved pack; an unknown profile returns 404 before owner assignment. "
            "creation_setup applies profile, hours, modules and first staff invitation in the "
            "same transaction; explicit setup overrides the pack. Invitation delivery follows "
            "commit and returns a private fallback link."
        ),
        responses={
            201: MakerspaceSerializer,
            400: _INVALID,
            **errors(401, 404, 409, 423, 503),
            403: OpenApiResponse(description="Only a superadmin can create a makerspace."),
        },
    ),
)
class MakerspaceListCreateView(generics.ListCreateAPIView):
    serializer_class = MakerspaceSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = None

    def get_permissions(self):
        # 593/1069: a superadmin-only write gets the class as well as the inline check.
        return [IsActiveSuperAdmin()] if self.request.method in ("POST",) else super().get_permissions()

    def create(self, request, *args, **kwargs):
        if not (request.user.is_superuser or request.user.role == User.Role.SUPERADMIN):
            raise PermissionDenied()
        response = super().create(request, *args, **kwargs)
        # First-staff delivery can return a private invitation fallback link.
        response["Cache-Control"] = "no-store"
        return response

    def get_queryset(self):
        # The staff console switcher must list a makerspace for any staff role
        # that has a surface there — including print managers, who hold only
        # MANAGE_PRINTING (no VIEW_INVENTORY). Scope by the union so a pure print
        # manager isn't stuck on an empty list / "No makerspace" screen. Create
        # (POST) stays superadmin-only in perform_create, so widening the read
        # scope here doesn't grant anyone new write access.
        queryset = servable_queryset()
        actor = self.request.user
        origin_scope = origin_scoped_makerspace_id(self.request)
        scope = rbac.makerspaces_for_actions(
            actor,
            *sorted(rbac.ROLE_GRANTABLE_ACTIONS),
        )
        if not scope:
            return queryset.none()
        if scope is not rbac.ALL:
            queryset = queryset.filter(id__in=scope)
        if origin_scope is not None:
            queryset = queryset.filter(id=origin_scope)
        return queryset.order_by("name")

    def list(self, request, *args, **kwargs):
        # Serialize PER ROW: the full makerspace config (public_api_key, CORS
        # origins, SMTP host/username, module/theme config) is only for rows the
        # user can VIEW_INVENTORY. Rows reachable solely via MANAGE_PRINTING (a
        # print manager populating the switcher) get the slim serializer. A
        # mixed-role user (VIEW_INVENTORY in A, print-only in B) therefore sees A
        # in full and B slim — choosing one serializer for the whole list would
        # leak B's config. Settings writes stay MANAGE_MAKERSPACE-gated elsewhere.
        view_scope = rbac.makerspaces_for_action(
            request.user, rbac.Action.VIEW_INVENTORY
        )
        context = self.get_serializer_context()

        def serialize(makerspace):
            can_view = view_scope is rbac.ALL or makerspace.id in view_scope
            serializer = (
                MakerspaceSerializer if can_view else MakerspaceSwitcherSerializer
            )
            return serializer(makerspace, context=context).data

        return Response([serialize(item) for item in self.filter_queryset(self.get_queryset())])

    @transaction.atomic
    def perform_create(self, serializer):
        if not (
            self.request.user.is_superuser
            or self.request.user.role == User.Role.SUPERADMIN
        ):
            raise PermissionDenied()
        instance = serializer.save(created_by=self.request.user)
        audit.record(
            self.request.user,
            "makerspace.created",
            makerspace=instance,
            target=instance,
        )


@extend_schema_view(
    get=extend_schema(
        tags=["Admin makerspaces"],
        summary="Retrieve a makerspace's settings",
        responses={200: MakerspaceSerializer, 401: OpenApiResponse(description="Authentication required."), 404: _NOT_FOUND},
    ),
    patch=extend_schema(
        tags=["Admin makerspaces"],
        summary="Update a makerspace's settings",
        description=(
            "Needs manage_makerspace. `enabled_modules` is superadmin-owned and edited only "
            "in /control/ or the module console: a body carrying it is refused with 403. "
            "Feature deltas require the current features_version and return 409 stale_version on a mismatch."
        ),
        responses={
            200: MakerspaceSerializer,
            400: _INVALID,
            401: OpenApiResponse(description="Authentication required."),
            403: OpenApiResponse(description="The body carries `enabled_modules`."),
            404: _NOT_FOUND,
            409: OpenApiResponse(ErrorSerializer, description=(
                "`stale_version`, or switch-off blocked by `machine_sessions_open`, `tagout_open`, or `pauses_active`."
            )),
        },
    ),
)
class MakerspaceDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = MakerspaceSerializer
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        return MakerspaceSerializer

    def get_queryset(self):
        actor = self.request.user
        queryset = servable_queryset()
        action = (
            rbac.Action.MANAGE_MAKERSPACE
            if self.request.method == "PATCH"
            else rbac.Action.VIEW_INVENTORY
        )
        return rbac.scope_by_action(self.request.user, action, queryset, field="id")

    def get_object(self):
        # 593: staff standing without the action is 403; no standing (or a missing/unservable row) stays 404.
        action = (
            rbac.Action.MANAGE_MAKERSPACE
            if self.request.method == "PATCH"
            else rbac.Action.VIEW_INVENTORY
        )
        gate_local_action(
            self.request.user, action, servable_queryset(), field="id", pk=self.kwargs[self.lookup_field])
        self._makerspace_object = super().get_object()
        return self._makerspace_object

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        # Validate the feature delta against the same row this request will save.
        # Other writers and feature-gated services serialize on this row as well.
        current = self.get_object()
        locked = Makerspace.objects.select_for_update(no_key=True).get(pk=current.pk)
        serializer = self.get_serializer(locked, data=request.data, partial=kwargs.get("partial", False))
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(serializer.data)

    def perform_update(self, serializer):
        # Feature OFF must serialize with services that re-check the same row under
        # lock. Otherwise a station sync can pass its gate while this PATCH commits OFF.
        with transaction.atomic():
            requested = set(serializer.validated_data)
            before = settings_audit.snapshot(serializer.instance, requested)
            previous_features = list(serializer.instance.enabled_features)
            previous_domain = serializer.instance.frontend_domain
            previous_locale = serializer.instance.default_locale
            previous_geofence = {
                "enabled": serializer.instance.geofence_enabled,
                "configured": serializer.instance.geofence_effective,
                "radius_m": serializer.instance.geofence_radius_m,
                "latitude": str(serializer.instance.geofence_latitude),
                "longitude": str(serializer.instance.geofence_longitude),
            }
            instance = serializer.save()
            audit.record(
                self.request.user,
                "makerspace.updated",
                makerspace=instance,
                target=instance,
                meta={
                    "fields": settings_audit.changed_fields(before, instance, requested)
                },
            )
            if previous_locale != instance.default_locale:
                audit.record(
                    self.request.user, "makerspace.default_locale_changed", makerspace=instance,
                    target=instance, meta={"before": previous_locale, "after": instance.default_locale},
                )
            if previous_domain != instance.frontend_domain:
                record_domain_change(self.request.user, instance, previous_domain)
            if previous_features != instance.enabled_features:
                record_features_changed(self.request.user, instance, previous_features,
                                        instance.enabled_features, via="console")
            current_geofence = {
                "enabled": instance.geofence_enabled,
                "configured": instance.geofence_effective,
                "radius_m": instance.geofence_radius_m,
                "latitude": str(instance.geofence_latitude),
                "longitude": str(instance.geofence_longitude),
            }
            if previous_geofence != current_geofence:
                audit.record(
                    self.request.user,
                    "makerspace.geofence_updated",
                    makerspace=instance,
                    target=instance,
                    meta=current_geofence,
                )


from apps.admin_api.views_loan_policy import ReturnPolicyView  # noqa: E402,F401
