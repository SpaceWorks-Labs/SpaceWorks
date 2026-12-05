"""Single sign-on (OIDC) providers in the web superadmin console (#190, parity with /control/).

List, add and change; never delete, for the same reason as /control/: deleting a provider
would orphan every linked sign-in that names it. Disable it instead. Every save is the
same audit row as /control/ (``platform.oidc_provider_saved``) with ``via=console``.
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models_oidc import OidcProvider
from apps.accounts.oidc_provider_guards import oidc_change_refusal, proposed_row
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.openapi_errors import errors

TAGS = ["Platform security"]
EDITABLE = ("slug", "display_name", "kind", "hosted_project", "firebase_api_key", "firebase_auth_domain",
            "upstream_providers", "issuer", "jwks_url", "client_id", "is_enabled", "allow_auto_link")
DERIVED = ("issuer", "jwks_url", "client_id")


class OidcProviderSerializer(serializers.ModelSerializer):
    """Generic OIDC rows take issuer, JWKS URL and client id; Supabase/Firebase rows take one public
    input (`hosted_project`) and the three are derived on save -- anything sent for them is ignored.
    Clerk rows take the frontend API URL (`hosted_project`) and the client id; issuer and JWKS URL derive.
    `client_secret` (Clerk) is write-only and stored encrypted; `client_secret_set` says whether one exists."""

    client_secret = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=4096)
    clear_client_secret = serializers.BooleanField(write_only=True, required=False)
    client_secret_set = serializers.BooleanField(read_only=True)

    class Meta:
        model = OidcProvider
        fields = ("id", *EDITABLE, "client_secret", "clear_client_secret", "client_secret_set",
                  "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")
        extra_kwargs = {name: {"required": False, "allow_blank": True} for name in DERIVED}

    def create(self, validated_data):
        secret = validated_data.pop("client_secret", "")
        validated_data.pop("clear_client_secret", None)
        if validated_data.get("kind") == "clerk":
            # Decision 1054, O1: a Clerk row starts with auto-link OFF unless the superadmin sets it.
            validated_data.setdefault("allow_auto_link", False)
        provider = OidcProvider(**validated_data)
        if provider.kind == "clerk" and secret:
            provider.set_client_secret(secret)
        provider.save()
        return provider

    def update(self, instance, validated_data):
        secret = validated_data.pop("client_secret", "")
        clear = validated_data.pop("clear_client_secret", False)
        for name, value in validated_data.items():
            setattr(instance, name, value)
        if instance.kind == "clerk":
            if clear:
                instance.set_client_secret("")
            elif secret:
                instance.set_client_secret(secret)
        instance.save()
        return instance

    def validate(self, attrs):
        from apps.accounts.hosted_idp_config import derive_hosted_fields, hosted_config_problem

        candidate = OidcProvider(**{field.name: getattr(self.instance, field.name) for field in
                                    OidcProvider._meta.concrete_fields} if self.instance else {})
        for name, value in attrs.items():
            setattr(candidate, name, value)
        problem = hosted_config_problem(candidate)
        if problem:
            raise serializers.ValidationError({"hosted_project": problem})
        derive_hosted_fields(candidate)
        if candidate.kind == "oidc" and not all(getattr(candidate, name).strip() for name in DERIVED):
            raise serializers.ValidationError({name: "This field is required." for name in DERIVED
                                               if not getattr(candidate, name).strip()})
        derived = {name: getattr(candidate, name) for name in DERIVED}
        if candidate.kind == "clerk":
            derived["hosted_project"] = candidate.hosted_project
        return {**attrs, **derived}


def _record(actor, provider, *, created, changed):
    audit.record(actor, "platform.oidc_provider_saved", target=provider,
                 meta={"via": "console", "created": created, "changed_fields": changed})


class OidcProviderListCreateView(RecentReauthenticationMixin, GenericAPIView):
    permission_classes = [IsActiveSuperAdmin]
    serializer_class = OidcProviderSerializer

    @extend_schema(tags=TAGS, summary="List single sign-on (OIDC) providers",
                   responses={200: OidcProviderSerializer(many=True), **errors(401, 403)})
    def get(self, request):
        page = self.paginate_queryset(OidcProvider.objects.all())
        return self.get_paginated_response(OidcProviderSerializer(page, many=True).data)

    @extend_schema(tags=TAGS, summary="Add a single sign-on (OIDC) provider", request=OidcProviderSerializer,
                   responses={201: OidcProviderSerializer, **errors(400, 401, 403)})
    def post(self, request):
        body = OidcProviderSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        provider = body.save()
        _record(request.user, provider, created=True, changed=sorted(body.validated_data))
        return Response(OidcProviderSerializer(provider).data, status=status.HTTP_201_CREATED)


class OidcProviderDetailView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    @extend_schema(tags=TAGS, summary="Change a single sign-on (OIDC) provider (disable it rather than delete)",
                   request=OidcProviderSerializer, responses={200: OidcProviderSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request, pk):
        provider = get_object_or_404(OidcProvider, pk=pk)
        body = OidcProviderSerializer(provider, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        # Same refusals as the /control/ form: never re-point linked sign-ins, never strand anyone.
        refusal = oidc_change_refusal(provider, proposed_row(provider, body.validated_data))
        if refusal:
            return Response({"detail": refusal, "code": "oidc_provider_change_refused"},
                            status=status.HTTP_400_BAD_REQUEST)
        changed = sorted(field for field, value in body.validated_data.items()
                         if field not in ("client_secret", "clear_client_secret") and getattr(provider, field) != value)
        if body.validated_data.get("client_secret") or body.validated_data.get("clear_client_secret"):
            changed.append("client_secret")
        provider = body.save()
        if getattr(provider, "secret_blanked", False) and "client_secret" not in changed:
            changed.append("client_secret")  # field name only; the repoint blanked it (decision 1054, V2)
        _record(request.user, provider, created=False, changed=changed)
        return Response(OidcProviderSerializer(provider).data)
