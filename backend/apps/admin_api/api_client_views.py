from django.utils.translation import gettext
from apps.core.lock_order import lock_audited_rows, lock_makerspace_rows
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
import secrets
from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts import rbac
from apps.integrations import outbound_names
from apps.admin_api.api_client_serializers import (
    ApiClientSerializer,
    ApiClientCreateResponseSerializer,
)
from apps.admin_api.api_client_serializers_clients import (
    ETAG_RESPONSE_HEADER, IF_MATCH_HEADER, ApiClientChanged, client_etag, require_unprivileged_update,
)
from apps.admin_api.api_key_request_views import (
    ApiKeyRequestListCreateView as ApiKeyRequestListCreateView,
)
from apps.admin_api.permissions import IsActiveStaff
from apps.apiclients.models import ApiClient
from apps.apiclients.scope_grants import (
    TENANT_GRANTABLE_SCOPES,
    actor_may_grant_privileged_scopes,
)
from apps.apiclients.services import sync_makerspace_origins
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import limits
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.constants import PRIVATE_NO_STORE


ERRORS = {401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer, 429: ErrorSerializer}
# Credential management is a rare, human act: one per-person budget covers every call.
THROTTLE = {"throttle_classes": [ScopedRateThrottle], "throttle_scope": "api_client_manage"}


def _visible_makerspace(actor, makerspace_id):
    makerspace = get_object_or_404(
        rbac.scope_by_visibility_or_action(
            actor,
            rbac.Action.MANAGE_MAKERSPACE,
            servable_queryset(),
            field="id",
        ),
        pk=makerspace_id,
    )
    if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk):
        raise PermissionDenied()
    return makerspace


def _visible_clients(actor):
    return rbac.scope_by_visibility_or_action(
        actor, rbac.Action.MANAGE_MAKERSPACE, ApiClient.objects.all()
    )


def _related_makerspace(makerspace_id):
    if makerspace_id is None:
        return None
    return Makerspace.objects.get(pk=makerspace_id)


@extend_schema_view(
    get=extend_schema(responses={200: ApiClientSerializer(many=True), **ERRORS}),
    post=extend_schema(responses={201: ApiClientCreateResponseSerializer, **ERRORS}),
)
@extend_schema(tags=["API clients"], summary="List or create makerspace API clients")
class ApiClientListCreateView(RecentReauthenticationMixin, generics.ListCreateAPIView):
    serializer_class = ApiClientSerializer
    permission_classes = [IsActiveStaff]
    throttle_classes = THROTTLE["throttle_classes"]
    throttle_scope = THROTTLE["throttle_scope"]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["makerspace_id"] = self.kwargs.get("makerspace_id")
        return context

    def get_queryset(self):
        makerspace = _visible_makerspace(
            self.request.user, self.kwargs["makerspace_id"]
        )
        return (
            ApiClient.objects.select_related("makerspace")
            .filter(makerspace=makerspace)
            .order_by("label")
        )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        makerspace = _visible_makerspace(request.user, self.kwargs["makerspace_id"])
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2301
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        makerspace = get_object_or_404(lock_makerspace_rows((makerspace.pk,), role="write", no_key=True))
        outbound_names.require_for_scopes(request.user, makerspace.pk, serializer.validated_data["scopes"])
        limits.check_quota(makerspace, "api_clients", adding=1)
        try:
            client, secret = ApiClient.issue(
                label=serializer.validated_data["label"],
                makerspace=makerspace,
                allowed_origins=serializer.validated_data["allowed_origins"],
                created_by=request.user,
                client_type=serializer.validated_data.get("client_type", "server"),
                scopes=serializer.validated_data["scopes"],
                rate_limit_tier=serializer.validated_data.get("rate_limit_tier", "standard"),
            )
        except DjangoValidationError as exc:
            raise ValidationError(getattr(exc, "message_dict", exc.messages)) from exc
        client.is_active = serializer.validated_data.get("is_active", True)
        client.save(update_fields=["is_active", "updated_at"])
        sync_makerspace_origins(makerspace)
        data = self.get_serializer(client).data
        data["client_secret"] = secret
        audit.record(
            request.user,
            "api_client.created",
            makerspace=makerspace,
            target=client,
            meta={
                "allowed_origins": client.allowed_origins,
                "scopes": client.scopes,
            },
        )
        response = Response(data, status=status.HTTP_201_CREATED)
        response["Cache-Control"] = PRIVATE_NO_STORE  # a one-time secret: never cached
        return response


@extend_schema_view(
    get=extend_schema(parameters=[ETAG_RESPONSE_HEADER], responses={200: ApiClientSerializer, **ERRORS}),
    patch=extend_schema(responses={200: ApiClientSerializer, **ERRORS}),
    delete=extend_schema(responses={204: None, **ERRORS}),
)
@extend_schema(tags=["API clients"], summary="Retrieve, update, or delete API client")
class ApiClientDetailView(RecentReauthenticationMixin, generics.RetrieveUpdateDestroyAPIView):
    serializer_class = ApiClientSerializer
    permission_classes = [IsActiveStaff]
    throttle_classes = THROTTLE["throttle_classes"]
    throttle_scope = THROTTLE["throttle_scope"]
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return _visible_clients(self.request.user).select_related("makerspace")

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        return Response(self.get_serializer(instance).data, headers={
            "ETag": client_etag(instance), "Cache-Control": PRIVATE_NO_STORE,
        })

    def get_object(self):
        instance = super().get_object()
        if not rbac.can(self.request.user, rbac.Action.MANAGE_MAKERSPACE, instance.makerspace_id):
            raise PermissionDenied()
        if self.request.method in ("PATCH", "DELETE") and instance.makerspace_id is not None:
            require_space_wide(self.request.user, instance.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        return instance

    def perform_update(self, serializer):
        changing_scopes = "scopes" in serializer.validated_data
        changing_scope_ceiling = (
            changing_scopes or "client_type" in serializer.validated_data)
        with transaction.atomic():
            makerspace_id = serializer.instance.makerspace_id
            spaces = lock_makerspace_rows((makerspace_id,), role="write", no_key=True)
            makerspace = spaces.get() if makerspace_id is not None else None
            # Every PATCH re-reads the row under FOR UPDATE: serializer.save() full-saves
            # the instance, so a stale one would overwrite a concurrent revoke/rename.
            # Do not join the nullable makerspace FK in this FOR UPDATE query.
            serializer.instance = ApiClient.objects.select_for_update().get(
                pk=serializer.instance.pk
            )
            previous_scopes = list(serializer.instance.scopes)
            outbound_names.require_for_change(self.request.user, serializer.instance, serializer.validated_data)
            if serializer.instance.makerspace_id != makerspace_id:
                raise PermissionDenied()
            serializer.instance.makerspace = makerspace
            was_active = serializer.instance.is_active
            reactivating = not was_active and serializer.validated_data.get("is_active") is True
            if not actor_may_grant_privileged_scopes(self.request.user):
                require_unprivileged_update(serializer.instance, serializer.validated_data, reactivating)
            if changing_scope_ceiling:
                serializer.validate_client_type_scope_ceiling(serializer.validated_data)
            if reactivating and makerspace is not None:
                limits.check_quota(makerspace, "api_clients", adding=1)
            before = {field: getattr(serializer.instance, field) for field in serializer.validated_data}
            instance = serializer.save()
            audit.record(self.request.user, "api_client.updated", makerspace=makerspace, target=instance,
                         meta={"before": before, "after": {field: getattr(instance, field) for field in before}})
            if changing_scopes and previous_scopes != instance.scopes:
                audit.record(
                    self.request.user,
                    "api_client.scopes_changed",
                    makerspace=makerspace,
                    target=instance,
                    meta={"previous_scopes": previous_scopes, "scopes": instance.scopes},
                )
            if was_active != instance.is_active:
                # Revoking keeps the row (and its audit trail); deleting removes it. Literal
                # actions, so the audit catalogue labels each one.
                if instance.is_active:
                    audit.record(self.request.user, "api_client.reactivated", makerspace=makerspace, target=instance)
                else:
                    audit.record(self.request.user, "api_client.revoked", makerspace=makerspace, target=instance,
                                 meta={"platform_actor": actor_may_grant_privileged_scopes(self.request.user)})
            sync_makerspace_origins(instance.makerspace)

    @transaction.atomic
    def perform_destroy(self, instance):
        list(lock_makerspace_rows((instance.makerspace_id,), role="write", no_key=True))
        instance = get_object_or_404(ApiClient.objects.select_for_update(), pk=instance.pk,
                                     makerspace_id=instance.makerspace_id)
        makerspace = instance.makerspace
        audit.record(
            self.request.user,
            "api_client.deleted",
            makerspace=makerspace,
            target=instance,
        )
        instance.delete()
        sync_makerspace_origins(makerspace)


@extend_schema(
    tags=["API clients"],
    summary="Rotate API client secret",
    request=None,
    parameters=[IF_MATCH_HEADER, ETAG_RESPONSE_HEADER],
    responses={200: ApiClientCreateResponseSerializer, 412: ErrorSerializer, **ERRORS},
)
class ApiClientRotateSecretView(RecentReauthenticationMixin, generics.GenericAPIView):
    serializer_class = ApiClientSerializer
    permission_classes = [IsActiveStaff]
    throttle_classes = THROTTLE["throttle_classes"]
    throttle_scope = THROTTLE["throttle_scope"]

    def get_queryset(self):
        return _visible_clients(self.request.user)

    def post(self, request, *args, **kwargs):
        with transaction.atomic():
            rows = self.get_queryset().filter(pk=self.kwargs["pk"])
            client = get_object_or_404(lock_audited_rows(rows, role="write", of=("self",)))
            if not rbac.can(request.user, rbac.Action.MANAGE_MAKERSPACE, client.makerspace_id):
                raise PermissionDenied()
            if client.makerspace_id is not None:
                require_space_wide(request.user, client.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
            client.makerspace = _related_makerspace(client.makerspace_id)
            self.check_object_permissions(request, client)
            # Replacing a credential grants access to its existing scopes. Check
            # the locked row so a concurrent scope update cannot widen that access.
            if (
                set(client.scopes) - TENANT_GRANTABLE_SCOPES
                and not actor_may_grant_privileged_scopes(request.user)
            ):
                raise PermissionDenied(
                    gettext("Only a global superadmin may rotate a client with privileged scopes.")
                )
            outbound_names.require_for_scopes(request.user, client.makerspace_id, client.scopes)
            if_match = request.headers.get("If-Match")
            if if_match is not None and client_etag(client) != if_match.strip():
                raise ApiClientChanged(gettext("This API client changed. Refresh it before rotating its secret."))
            current_secret = client.get_secret()
            raw_secret = secrets.token_urlsafe(32)
            while secrets.compare_digest(raw_secret, current_secret):
                raw_secret = secrets.token_urlsafe(32)
            grace_expires_at = timezone.now() + timedelta(hours=24)
            client.previous_secret_encrypted = client.secret_encrypted
            client.previous_secret_valid_until = grace_expires_at
            client.set_secret(raw_secret)
            client.save(update_fields=(
                "secret_encrypted", "previous_secret_encrypted", "previous_secret_valid_until", "updated_at",
            ))
            audit.record(
                request.user,
                "api_client.secret_rotated",
                makerspace=client.makerspace,
                target=client,
                meta={
                    "grace_window_opened": True,
                    "previous_secret_valid_until": grace_expires_at.isoformat(),
                },
            )
        data = ApiClientSerializer(client, context=self.get_serializer_context()).data
        data["client_secret"] = raw_secret
        return Response(data, headers={"ETag": client_etag(client), "Cache-Control": PRIVATE_NO_STORE})
