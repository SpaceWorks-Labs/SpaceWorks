from contextlib import ExitStack

from django.http import JsonResponse
from django.urls import Resolver404, resolve

from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.origin_scope_routes import authoritative_route_resolution
from apps.makerspaces.servability import servable_queryset
from apps.space_controls.errors import SpaceSuspended
from apps.tenant_migration.gate_errors import (
    SourceMigrationGateClosed,
    SourceMigrationGateUnavailable,
)
from apps.tenant_migration.gate_locks import (
    shared_boundary,
    unscoped_writer_shared_boundary,
)
from apps.tenant_migration.gate_policy import HTTP_EXEMPTIONS, PROVIDER_INGRESS_ROUTES
from apps.tenant_migration.gate_policy_http import SELF_LOCKING_HTTP_ROUTES
from apps.tenant_migration.gate_runtime import has_tenant_lock_key
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write as boundary_tenant_write
from apps.space_controls.superadmin_bypass import mark_dispatched


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


class SourceMigrationGateMiddleware:
    """Hold the source-gate lock around every state-changing HTTP dispatch."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method in SAFE_METHODS:
            return self.get_response(request)
        from apps.integrations.notification_cutover import boundary
        with boundary():
            return self._write(request)

    def _write(self, request):
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return self.get_response(request)
        request.resolver_match = match
        if match.view_name in PROVIDER_INGRESS_ROUTES:
            # Signature validation and durable receipts are deployment operations.
            # In particular, sender-level STOP must not wait for a tenant freeze.
            # An outer tenant/unscoped lock here would invert the processor's
            # sender/cutover/source lock order. Tenant status/proof application
            # remains protected by its own inner tenant_write transaction.
            return self.get_response(request)
        targets, recognized = authoritative_route_resolution(request)
        try:
            makerspace_ids = _makerspace_ids(request, match, targets, recognized)
        except SourceMigrationGateUnavailable as exc:
            return _unavailable_response(exc)
        from apps.space_controls import superadmin_bypass
        from apps.space_controls.write_policy import http_context
        bypass = superadmin_bypass.for_request(request, match.url_name or "")
        addressed = bool(targets or {"makerspace_slug", "public_code"}.intersection(match.kwargs))
        with http_context(request.path_info, match.url_name or ""), superadmin_bypass.scope(bypass):
            return self._dispatch(request, match, makerspace_ids, addressed)

    def _dispatch(self, request, match, makerspace_ids, addressed):
        try:
            refusal_exempt = match.view_name in HTTP_EXEMPTIONS
            if match.view_name in SELF_LOCKING_HTTP_ROUTES:
                # The view takes the exclusive gate lock itself; a request-scoped shared hold would self-deadlock it.
                mark_dispatched()
                return self.get_response(request)
            with ExitStack() as locks:
                if makerspace_ids:
                    lock = shared_boundary if refusal_exempt else boundary_tenant_write
                    for makerspace_id in makerspace_ids:
                        locks.enter_context(lock(makerspace_id))
                else:
                    locks.enter_context(unscoped_writer_shared_boundary())
                mark_dispatched()
                request._source_gate_locks = locks
                try:
                    return self.get_response(request)
                finally:
                    del request._source_gate_locks
        except SourceMigrationGateClosed as exc:
            exc = _lifecycle_refusal(exc, makerspace_ids)
            if addressed and hasattr(match.func, "cls"):
                # Stop at process_view after the ordinary request middleware has run.
                # Response middleware then handles CORS, locale, and security headers.
                request.source_gate_refusal = (makerspace_ids, exc)
                return self.get_response(request)
            return _locked_response(exc)
        except SourceMigrationGateUnavailable as exc:
            return _unavailable_response(exc)

    def process_view(self, request, view_func, view_args, view_kwargs):
        refusal = getattr(request, "source_gate_refusal", None)
        if refusal is None:
            return None
        targets, exc = refusal
        return _api_refusal(request, request.resolver_match, targets, exc)

    def process_exception(self, request, exception):
        """Render refusals raised after authentication resolves the tenant."""
        if not isinstance(exception, (SourceMigrationGateClosed, SourceMigrationGateUnavailable)):
            return None
        try:
            # Django calls this hook inside get_response. End the writer boundary
            # before any refusal replay, including its throttles and rendering.
            locks = getattr(request, "_source_gate_locks", None)
            if locks is not None:
                locks.close()
            if isinstance(exception, SourceMigrationGateUnavailable):
                return _unavailable_response(exception)
            match = getattr(request, "resolver_match", None)
            original = getattr(exception, "admission_request", None)
            if original is not None and match is not None and hasattr(match.func, "cls"):
                targets, recognized = authoritative_route_resolution(original)
                targets = _makerspace_ids(original, match, targets, recognized)
                if targets:
                    return _api_refusal(request, match, targets, _lifecycle_refusal(exception, targets),
                                        original=original)
            if match is not None and exception.code == SourceMigrationGateClosed.code:
                targets, recognized = authoritative_route_resolution(request)
                exception = _lifecycle_refusal(exception, _makerspace_ids(request, match, targets, recognized))
            return _locked_response(exception)
        except SourceMigrationGateUnavailable as exc:
            return _unavailable_response(exc)


def _api_refusal(request, match, targets, exc, *, original=None):
    from apps.tenant_migration.locked_request import locked_api_response

    try:
        return locked_api_response(request, match, targets, exc, _lock_payload(exc), original=original)
    except SourceMigrationGateUnavailable as unavailable:
        return _unavailable_response(unavailable)


def _lifecycle_refusal(refusal, targets):
    # The source gate checks the freeze first. A pause owns the HTTP response
    # even when the source boundary also forbids the write.
    if refusal.code == SourceMigrationGateClosed.code and Makerspace.objects.filter(
        pk__in=targets, lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
    ).exists():
        return SpaceSuspended()
    return refusal


def _makerspace_ids(request, match, targets, route_recognized):
    # Unresolved targets fall through to an unscoped lock. Resolved spaces
    # without a supported lock key refuse admission.
    if targets:
        return tuple(target for target in sorted(targets) if has_tenant_lock_key(target))
    selected = getattr(request, "selected_makerspace_id", None)
    if selected is not None:
        return (selected,) if has_tenant_lock_key(selected) else ()

    identifier = match.kwargs.get("makerspace_slug")
    if identifier is not None:
        makerspace_id = _public_identifier_makerspace_id(identifier)
        return (makerspace_id,) if has_tenant_lock_key(makerspace_id) else ()

    public_code = match.kwargs.get("public_code")
    if public_code is not None:
        try:
            makerspace_id = Makerspace.objects.filter(
                public_code__iexact=str(public_code or ""),
                lifecycle_state=Makerspace.LifecycleState.ACTIVE,
            ).values_list("pk", flat=True).first()
        except Exception:
            makerspace_id = None
        return (makerspace_id,) if has_tenant_lock_key(makerspace_id) else ()
    if route_recognized:
        # A known object/path route that did not resolve must retain the view's own
        # 404/403 outcome. Neither Origin nor X-Makerspace-Id may substitute a lock.
        return ()

    try:
        origin_scope = origin_scoped_makerspace_id(request)
    except Exception:
        origin_scope = None
    if has_tenant_lock_key(origin_scope):
        return (origin_scope,)
    return ()


def _public_identifier_makerspace_id(identifier):
    """Resolve public slugs/codes without raising or changing the eventual view error."""
    value = str(identifier or "").strip()
    if not value:
        return None
    try:
        by_slug = servable_queryset(
            Makerspace.objects.filter(slug=value)
        ).values_list("pk", flat=True).first()
        if by_slug is not None:
            return by_slug
        return servable_queryset(
            Makerspace.objects.filter(public_code__iexact=value)
        ).values_list("pk", flat=True).first()
    except Exception:
        return None


def _lock_payload(exc):
    payload = {"detail": str(exc), "code": exc.code}
    if getattr(exc, "purpose", None):
        payload["purpose"] = exc.purpose
    return payload


def _locked_response(exc):
    return JsonResponse(_lock_payload(exc), status=423)


def _unavailable_response(exc):
    return JsonResponse({"detail": str(exc), "code": exc.code}, status=503)
