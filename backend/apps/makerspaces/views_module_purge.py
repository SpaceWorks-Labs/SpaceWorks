"""Platform web access to the existing irreversible per-module purge."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_serializer
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveSuperAdmin, gate_local_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.accounts import rbac
from apps.accounts.platform_authority import is_platform_superadmin
from apps.openapi_errors import errors
from config.locale_resolution import display

from .module_aliases import canonical_module_keys
from .module_purge import preview_module_purge, purge_module, purgeable_modules
from .servability import servable_queryset
from .views_capability_purge import CapabilityPurgeResultSerializer


class ModulePurgePlanSerializer(serializers.Serializer):
    key = serializers.CharField()
    summary = serializers.CharField()
    installed = serializers.BooleanField()


class ModulePurgePreviewSerializer(serializers.Serializer):
    key = serializers.CharField()
    counts = serializers.DictField(child=serializers.IntegerField(), help_text="Rows by model, including cascades.")
    private_keys = serializers.IntegerField()
    public_keys = serializers.IntegerField()
    pending_shop_charges = serializers.IntegerField()


class ModulePurgeReadSerializer(serializers.Serializer):
    plans = ModulePurgePlanSerializer(many=True)
    preview = ModulePurgePreviewSerializer(allow_null=True)


class ModulePurgeConfirmationSerializer(serializers.Serializer):
    key = serializers.CharField(max_length=64)
    confirm = serializers.CharField(max_length=64, help_text="The exact module key.")


class ModulePurgeBlockerSerializer(serializers.Serializer):
    code = serializers.CharField()
    count = serializers.IntegerField()


@extend_schema_serializer(component_name="ModulePurgeRefusal")
class ModulePurgeRefusalSerializer(ErrorSerializer):
    blockers = ModulePurgeBlockerSerializer(many=True, required=False)


def _space(actor, makerspace_id):
    if not is_platform_superadmin(actor):
        raise PermissionDenied()
    return gate_local_action(actor, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="id", pk=makerspace_id)


def _refusal(exc):
    fields = getattr(exc, "message_dict", {})
    if code := fields.get("code"):
        return Response({"code": code[0], "detail": gettext("The module has records that prevent purging."),
                         "blockers": getattr(exc, "purge_blockers", [])}, status=409)
    return Response({"code": "purge_refused", "detail": "; ".join(exc.messages)}, status=409)


class ModulePurgeView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=["Platform"], summary="List module purge plans or preview an uninstalled module",
                   parameters=[OpenApiParameter("key", str)],
                   responses={200: ModulePurgeReadSerializer, 409: ModulePurgeRefusalSerializer,
                              **errors(400, 401, 403, 404, 503)})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        installed = set(canonical_module_keys(space.enabled_modules or []))
        plans = [{**plan, "summary": display(plan["summary"]), "installed": plan["key"] in installed}
                 for plan in purgeable_modules()]
        preview = None
        if "key" in request.query_params:
            from apps.admin_api.views_modules import ModuleActionSerializer

            body = ModuleActionSerializer(data=request.query_params)
            body.is_valid(raise_exception=True)
            try:
                preview = preview_module_purge(space, body.validated_data["key"], request.user)
            except ValidationError as exc:
                return _refusal(exc)
        return Response(ModulePurgeReadSerializer({"plans": plans, "preview": preview}).data)

    @extend_schema(tags=["Platform"], summary="Permanently purge data from an uninstalled module",
                   description="Requires a platform superadmin, recent reauthentication and the exact module key.",
                   request=ModulePurgeConfirmationSerializer,
                   responses={200: CapabilityPurgeResultSerializer, 409: ModulePurgeRefusalSerializer,
                              **errors(400, 401, 403, 404, 423, 503)})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        body = ModulePurgeConfirmationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        key = body.validated_data["key"]
        if body.validated_data["confirm"] != key:
            return Response({"code": "confirm_mismatch", "detail": gettext("Type the module key exactly to confirm.")}, status=400)
        try:
            counts = purge_module(space, key, request.user)
        except ValidationError as exc:
            return _refusal(exc)
        return Response({"key": key, "counts": counts})
