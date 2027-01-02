import hashlib

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied

from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField

from apps.apiclients.models import ApiClient, ApiKeyRequest
from apps.apiclients.origin_validation import validate_exact_origins
from apps.apiclients.scope_grants import (
    CLIENT_TYPE_SCOPES,
    PEER_SCOPE_ERROR, TENANT_GRANTABLE_SCOPES,
    actor_may_grant_privileged_scopes,
    validate_grantable_scopes,
)
from apps.apiclients.scope_registry import BROWSER_SCOPES
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset

TENANT_CLIENT_TYPES = frozenset({"server", "peer"})
ETAG_RESPONSE_HEADER = OpenApiParameter("ETag", str, OpenApiParameter.HEADER, response=[200])
IF_MATCH_HEADER = OpenApiParameter("If-Match", str, OpenApiParameter.HEADER)


def client_etag(client):
    digest = hashlib.sha256(bytes(client.secret_encrypted))
    digest.update(client.updated_at.isoformat().encode("ascii"))
    return f'"{digest.hexdigest()}"'


class ApiClientChanged(APIException):
    status_code = 412
    default_code = "api_client_changed"


class ApiClientSerializer(serializers.ModelSerializer):
    scopes = serializers.ListField(
        child=serializers.CharField(max_length=100), required=True, allow_empty=False, max_length=100
    )
    allowed_origins = serializers.ListField(
        child=serializers.CharField(max_length=255), allow_empty=False, max_length=20
    )
    backend_base_url = serializers.SerializerMethodField()
    rotation_etag = serializers.SerializerMethodField()
    public_api_base_url = serializers.SerializerMethodField()
    public_makerspace_code = serializers.CharField(
        source="makerspace.public_code",
        read_only=True,
    )

    class Meta:
        model = ApiClient
        fields = [
            "id", "label", "client_id", "client_type", "scopes",
            "rate_limit_tier", "makerspace", "public_makerspace_code",
            "allowed_origins", "backend_base_url", "public_api_base_url",
            "is_active", "last_seen_at", "last_seen_ip", "created_at", "updated_at", "rotation_etag",
        ]
        read_only_fields = [
            "id", "client_id", "makerspace", "public_makerspace_code",
            "backend_base_url", "public_api_base_url", "created_at", "updated_at",
            "last_seen_at", "last_seen_ip",
        ]

    def validate_allowed_origins(self, value):
        try:
            return validate_exact_origins(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate_scopes(self, value):
        try:
            return validate_grantable_scopes(
                value,
                privileged=self._actor_may_set_privileged_fields(),
            )
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def _actor_may_set_privileged_fields(self):
        """Whether this actor may set globally privileged client fields/scopes.

        Shared by field-level and object-level validation so the two layers cannot
        disagree about who is privileged.
        """
        request = self.context.get("request")
        return actor_may_grant_privileged_scopes(getattr(request, "user", None))

    def validate_client_type_scope_ceiling(self, attrs):
        """Validate the requested state against this serializer's current instance."""
        client_type = attrs.get("client_type") or getattr(
            self.instance, "client_type", "server"
        )
        scopes = attrs.get("scopes", getattr(self.instance, "scopes", []))
        if client_type == "browser" and not set(scopes or []).issubset(BROWSER_SCOPES):
            raise serializers.ValidationError(
                {"scopes": gettext("Browser clients may only use public/read scopes.")}
            )
        if client_type == "peer" and not set(scopes or []).issubset(CLIENT_TYPE_SCOPES["peer"]):
            raise serializers.ValidationError({"scopes": PEER_SCOPE_ERROR})
        return attrs

    def validate(self, attrs):
        # Trust knobs remain global-only. Scope validation instead applies the tenant
        # grant ceiling, so tenant input is explicit and never silently discarded.
        if not self._actor_may_set_privileged_fields():
            attrs.pop("rate_limit_tier", None)
            # A Space Manager may choose a server or a peer (read-only) client: both
            # only narrow what the scopes already allow. Browser clients stay global-only.
            if attrs.get("client_type") not in TENANT_CLIENT_TYPES:
                attrs.pop("client_type", None)
        # PATCH validates the combined state after locking the instance in the view.
        return attrs if self.instance is not None else self.validate_client_type_scope_ceiling(attrs)

    def get_rotation_etag(self, obj) -> str:
        return client_etag(obj)

    def get_backend_base_url(self, _obj) -> str:
        request = self.context.get("request")
        return request.build_absolute_uri("/").rstrip("/") if request else ""

    def get_public_api_base_url(self, obj) -> str:
        request = self.context.get("request")
        if not request:
            return ""
        code = obj.makerspace.public_code if obj.makerspace_id else ""
        return request.build_absolute_uri(f"/api/v1/public/{code}/").rstrip("/")


class ApiClientScopeOptionSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()
    description = serializers.CharField()
    group = serializers.CharField()
    grantable = serializers.BooleanField()
    lock_reason = serializers.CharField(allow_null=True)
    client_types = serializers.ListField(
        child=serializers.ChoiceField(choices=["server", "browser", "peer"]),
        help_text="Client types this scope may be granted to.",
    )


class ApiClientScopeCatalogResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True, required=False)
    previous = serializers.CharField(allow_null=True, required=False)
    results = ApiClientScopeOptionSerializer(many=True)


class ApiClientCreateResponseSerializer(ApiClientSerializer):
    client_secret = serializers.CharField(read_only=True)

    class Meta(ApiClientSerializer.Meta):
        fields = [
            "id", "label", "client_id", "client_secret", "client_type", "scopes",
            "rate_limit_tier", "makerspace", "public_makerspace_code",
            "allowed_origins", "backend_base_url", "public_api_base_url",
            "is_active", "last_seen_at", "last_seen_ip", "created_at", "updated_at", "rotation_etag",
        ]
        read_only_fields = [
            *ApiClientSerializer.Meta.read_only_fields,
            "client_secret",
        ]


def require_unprivileged_update(client, data, reactivating):
    sensitive = reactivating or any(field in data and data[field] != getattr(client, field)
                                      for field in ("allowed_origins", "client_type"))
    if sensitive and set(client.scopes) - TENANT_GRANTABLE_SCOPES:
        raise PermissionDenied(code="privileged_api_client")
    if sensitive and not client.is_active:
        from apps.audit.models import AuditLog
        from django.db.models import Q

        revoked = AuditLog.objects.filter(
            makerspace_id=client.makerspace_id, target_type=client._meta.label_lower, target_id=str(client.pk),
            action="api_client.revoked",
        ).order_by("-pk").values("pk")[:1]
        if AuditLog.objects.filter(pk__in=revoked).filter(
            Q(meta__platform_actor=True) | (Q(meta__platform_actor__isnull=True) & (
                Q(actor__is_superuser=True) | Q(actor__role="superadmin")
            )),
        ).exists():
            raise PermissionDenied(code="platform_revoked_api_client")


class _ServableMakerspaceField(ConcealedPrimaryKeyRelatedField):
    def get_queryset(self):
        return servable_queryset()


class ApiKeyRequestSerializer(serializers.ModelSerializer):
    makerspace = _ServableMakerspaceField(queryset=Makerspace.objects.all())
    # Required explicitly so the model's blank/default=list cannot bypass validation.
    allowed_origins = serializers.ListField(
        child=serializers.CharField(max_length=255), allow_empty=False, max_length=20
    )

    class Meta:
        model = ApiKeyRequest
        fields = [
            "id", "makerspace", "label", "reason", "allowed_origins", "status",
            "resolution_note", "created_at", "resolved_at",
        ]
        read_only_fields = [
            "id", "status", "resolution_note", "created_at", "resolved_at",
        ]
        extra_kwargs = {"reason": {"max_length": 2000}}

    def validate_allowed_origins(self, value):
        try:
            return validate_exact_origins(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc)) from exc
