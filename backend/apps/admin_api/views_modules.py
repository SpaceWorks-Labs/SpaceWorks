"""Module install/uninstall surface for the Space Manager and the superadmin.

Owner decision #128 C-10 (superseding #77 Platform Q3): a Space Manager switches any
module on or off in their own space from the settings hub -- switching off keeps every
row, switching back on restores everything. On the managed platform, installing a module
whose usage is capped by a fair-use limit stays superadmin-only
(`module_switch_authority`), and every purge stays superadmin-only and outside this view.
The generic makerspace PATCH still refuses `enabled_modules`: this audited service path is
the only module writer.
"""

from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_modules import (
    ModuleGroupListSerializer, ModuleInstallResultSerializer, ModuleUninstallResultSerializer,
)
from apps.admin_api.serializers_staff_limits import agreed, confirm_field, shown_field
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.module_switch_authority import limit_gated, may_install, may_uninstall
from apps.makerspaces.module_groups import deployment_app_status, grouped_module_status
from apps.makerspaces.module_install import (
    ModuleInstallError,
    install_module,
    uninstall_module,
    uninstall_precheck,
)
from apps.makerspaces.module_profiles import PROFILES
from apps.makerspaces.open_work import open_work
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.staff_limit_release import limited_staff_names, staff_limits_confirmed
from apps.makerspaces.switch_off_guards import require_switch_authority
from apps.openapi_errors import errors

class ModuleActionSerializer(serializers.Serializer):
    """The one field either mutation takes.

    A real class rather than `inline_serializer`, which returns an *instance* and so
    cannot be called with `data=` at request time.
    """

    key = serializers.CharField(max_length=64)


class ModuleUninstallSerializer(ModuleActionSerializer):
    confirm_staff_limits = confirm_field()
    staff_limits_shown = shown_field()


class ModuleUninstallPrecheckSerializer(serializers.Serializer):
    installed = serializers.BooleanField()
    features_removed = serializers.ListField(child=serializers.CharField())


_ERRORS = {
    403: OpenApiResponse(description=(
        "Not this space's Space Manager or a superadmin; or, on the managed platform, a "
        "limit-gated module that only the superadmin may install."
    )),
    404: OpenApiResponse(
        description=(
            "Makerspace not found, archived, not active, or hidden from superadmins "
            "by its own manager."
        )
    ),
}


def _makerspace(actor, makerspace_id):
    # Archived spaces are excluded everywhere but /control/, and installing a module on
    # one would be a change nobody can see the effect of.
    # Resolved through rbac, like every other staff makerspace lookup.
    # 593: local staff without MANAGE_MAKERSPACE get 403; no-standing actors keep 404.
    return gate_local_action(actor, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="id", pk=makerspace_id)


def module_lock_reason(row):
    """Why a switch cannot be flipped by this actor, as a stable code the console words itself.

    `core` (always on), `not_shipped` (the deployment removed the owning app), `limit` (a
    managed fair-use limit makes install superadmin-only) or None. Derived from fields already
    on the row, so it never disagrees with the install route's own refusals.
    """
    if row["core"]:
        return "core"
    if not row["available"]:
        return "not_shipped"
    if not row["installed"] and row.get("install_requires_superadmin"):
        return "limit"
    return None


def feature_locks():
    """Decision 329 (c): feature switches this deployment cannot turn on, keyed by feature, as `not_shipped`.

    A feature whose own app (`FeatureDefinition.app_label`, e.g. `machines.maintenance` -> `maintenance`)
    or a module it needs is not shipped. Retired switches are hidden from the screen, so they are left out.
    """
    from apps.makerspaces.capabilities import FEATURES
    from apps.makerspaces.capability_definitions import RETIRED_FEATURES
    from apps.makerspaces.capability_eligibility import unavailable_features

    return {key: "not_shipped" for key in unavailable_features(FEATURES) if key not in RETIRED_FEATURES}


def feature_requirements():
    """The canonical direct prerequisites of every switchable feature (arch review 7).

    `modules` is the parent module plus `requires_modules`; `features` is `requires_features`. The
    console plans transitive enabling and dependent removal from this, so it never offers a switch
    the capability validator (`capability_validation.validate_capabilities`) would then refuse.
    """
    from apps.makerspaces.capability_definitions import FEATURE_DEFINITIONS, RETIRED_FEATURES
    from apps.makerspaces.capability_validation import feature_required_modules

    return {definition.key: {"modules": list(feature_required_modules(definition.key)),
                             "features": list(definition.requires_features)}
            for definition in FEATURE_DEFINITIONS if definition.key not in RETIRED_FEATURES}


def _groups(actor, makerspace):
    groups = grouped_module_status(makerspace)
    for group in groups:
        for row in group["modules"]:
            row["install_requires_superadmin"] = (
                not row["installed"] and not may_install(actor, makerspace, row["key"]))
            row["limits"] = limit_gated(makerspace, row["key"]) if not row["installed"] else []
            row["lock_reason"] = module_lock_reason(row)
    return groups


class ModuleGroupListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Platform"],
        summary="List module groups and their install state for a makerspace",
        responses={
            200: OpenApiResponse(ModuleGroupListSerializer, description="Grouped module status."),
            **errors(401, 403, 404),
        },
    )
    def get(self, request, makerspace_id):
        makerspace = _makerspace(request.user, makerspace_id)
        return Response(
            {
                "groups": _groups(request.user, makerspace),
                "feature_locks": feature_locks(),
                "feature_requirements": feature_requirements(),
                "limited_staff": limited_staff_names(makerspace, request.user),
                "open_work": open_work(makerspace.pk, request.user),
                # TOMBSTONED_APPS is a deployment decision: the superadmin's alone.
                "deployment": deployment_app_status() if is_platform_superadmin(request.user) else None,
                # The real /control/ URL (reverse on the admin site), never composed by the client.
                "capability_purge_url": reverse("admin:makerspaces_makerspace_capability_purge", args=[makerspace.pk])
                if is_platform_superadmin(request.user) else None,
                "profiles": [
                    {"key": key, "description": description}
                    for key, description in sorted(PROFILES.items())
                ],
            }
        )


def _apply_module_change(change, makerspace, key, actor):
    try:
        return change(makerspace, key, actor=actor)
    except ValidationError as exc:
        # The shared service preserves Django validation for non-API callers.
        if isinstance(exc.__cause__, APIException) and exc.__cause__.status_code == 409:
            raise exc.__cause__ from None
        raise


class ModuleInstallView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Platform"],
        summary="Install a module and everything it requires",
        request=ModuleActionSerializer,
        responses={
            200: OpenApiResponse(ModuleInstallResultSerializer, description="Keys newly installed."),
            400: OpenApiResponse(description="Unknown module, or not shipped by this deployment."),
            409: OpenApiResponse(ErrorSerializer, description=(
                "Switch-off blocked by `tagout_open`, `pauses_active`, or `machine_sessions_open`."
            )),
            **_ERRORS,
        },
    )
    def post(self, request, makerspace_id):
        makerspace = _makerspace(request.user, makerspace_id)
        require_switch_authority(request.user, makerspace.pk)
        serializer = ModuleActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not may_install(request.user, makerspace, serializer.validated_data["key"]):
            raise PermissionDenied({"detail": gettext("This module has a usage limit on this platform; ask the "
                                    "platform administrator to install it."), "code": "module_install_superadmin_only"})
        try:
            added = _apply_module_change(install_module, makerspace, serializer.validated_data["key"], request.user)
        except ModuleInstallError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ValidationError as exc:
            return Response({"detail": "; ".join(exc.messages), "code": "module_install_refused"},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"installed": added, "groups": _groups(request.user, makerspace)})


class ModuleUninstallView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Platform"], summary="Check whether a module can be uninstalled and list the switches it would clear",
        parameters=[OpenApiParameter("key", str, required=True)],
        responses={200: ModuleUninstallPrecheckSerializer,
                   **errors(400, 401, 403, 404, 409, e409="Active tag-out, session, or membership pause.")},
    )
    def get(self, request, makerspace_id):
        makerspace = _makerspace(request.user, makerspace_id)
        if not may_uninstall(request.user, makerspace):
            raise PermissionDenied()
        require_switch_authority(request.user, makerspace.pk)
        serializer = ModuleActionSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        try:
            preview = _apply_module_change(uninstall_precheck, makerspace, serializer.validated_data["key"], request.user)
        except (ModuleInstallError, ValidationError) as exc:
            detail = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            return Response({"detail": detail, "code": "module_uninstall_refused"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(preview)

    @extend_schema(
        tags=["Platform"],
        summary="Uninstall a module, keeping its data",
        description=(
            "Clears the capability key only. Rows, uploads and history are retained and "
            "reinstalling restores every surface. Destroying the data is a separate, "
            "irreversible step available to a platform superadmin through the module purge surface."
        ),
        request=ModuleUninstallSerializer,
        responses={
            200: OpenApiResponse(ModuleUninstallResultSerializer, description="Keys uninstalled."),
            400: OpenApiResponse(description="Core module, or required by an installed module."),
            409: OpenApiResponse(ErrorSerializer, description=(
                "Switch-off blocked by `tagout_open`, `pauses_active`, or `machine_sessions_open`, or "
                "`staff_limits_confirmation_required` (send `confirm_staff_limits` and `staff_limits_shown` once a person agreed)."
            )),
            **_ERRORS,
        },
    )
    def post(self, request, makerspace_id):
        makerspace = _makerspace(request.user, makerspace_id)
        serializer = ModuleUninstallSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not may_uninstall(request.user, makerspace):
            raise PermissionDenied()
        require_switch_authority(request.user, makerspace.pk)
        try:
            with staff_limits_confirmed(agreed(serializer.validated_data)):
                removed = _apply_module_change(uninstall_module, makerspace, serializer.validated_data["key"], request.user)
        except ModuleInstallError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except ValidationError as exc:
            return Response({"detail": "; ".join(exc.messages), "code": "module_uninstall_refused"},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"uninstalled": removed, "groups": _groups(request.user, makerspace)})
