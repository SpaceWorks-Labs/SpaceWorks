from contextlib import ExitStack

from django.http import JsonResponse
from django.urls import Resolver404, resolve

from apps.apiclients.read_prefixes import requires_signed_read
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.origin_scope_routes import authoritative_route_resolution
from apps.makerspaces.servability import servable_queryset
from apps.space_controls.errors import SpaceSuspended
from apps.space_controls.personal_rights import refusal_detail
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable
from apps.tenant_migration.gate_locks import shared_boundary, unscoped_writer_shared_boundary
from apps.tenant_migration.gate_policy import HTTP_EXEMPTIONS, PROVIDER_INGRESS_ROUTES
from apps.tenant_migration.gate_policy_http import SELF_LOCKING_HTTP_ROUTES
from apps.tenant_migration.hidden_space_answers import conceal_hidden_refusal
from apps.tenant_migration.gate_runtime import has_tenant_lock_key
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write as boundary_tenant_write
from apps.tenant_migration.http_tenant_absence import tenant_target_absent
from apps.tenant_migration.http_tenant_registry import (
    MUTATING_READS, SAFE_METHODS, api_route, conceals_suspended_read, is_tenant_write,
)
from apps.tenant_migration.http_tenant_resolution import declaration_for, resolve_tenant_targets
from apps.tenant_migration.move_download import download_permit, move_download
from apps.space_controls.superadmin_bypass import mark_dispatched


class SourceMigrationGateMiddleware:
    """Resolve the route's tenant before dispatch and hold the write boundary."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        safe = request.method in SAFE_METHODS
        if safe and not request.path_info.startswith("/api/"):
            return self.get_response(request)
        try:
            match = resolve(request.path_info, urlconf=getattr(request, "urlconf", None))
        except Resolver404:
            return self.get_response(request)
        request.resolver_match = match
        if safe:
            return conceal_hidden_refusal(request, self._read(request, match))
        from apps.integrations.notification_cutover import boundary
        with boundary():
            return conceal_hidden_refusal(request, self._write(request, match))

    def _read(self, request, match):
        if request.method == "OPTIONS" and match.view_name == "public-technician-opt-in":
            return self.get_response(request)
        if requires_signed_read(request.path_info) and match.view_name not in MUTATING_READS:
            # HMAC admission resolves the tenant and checks servability after
            # verifying the signature and claiming the nonce.
            return self.get_response(request)
        # Freeze and read-only protect mutations. Suspension also conceals reads.
        if match.view_name not in HTTP_EXEMPTIONS or match.view_name in MUTATING_READS:
            try:
                declaration = declaration_for(match, request.method)
                targets = resolve_tenant_targets(request, match, declaration)
                if targets and match.view_name in MUTATING_READS and request.method in {"GET", "HEAD"}:
                    ids = tuple(target for target in sorted(targets) if has_tenant_lock_key(target))
                    return self._dispatch(request, match, ids)
            except SourceMigrationGateUnavailable as exc:
                return self._refuse_before_dispatch(request, match, (), exc)
            if targets and conceals_suspended_read(declaration, match.view_name):
                from apps.space_controls.superadmin_bypass import bearer_superadmin

                if Makerspace.objects.filter(pk__in=targets, lifecycle_state=Makerspace.LifecycleState.SUSPENDED).exists():
                    if bearer_superadmin(request) is None:
                        return self._refuse_before_dispatch(request, match, tuple(sorted(targets)), SpaceSuspended())
        return self.get_response(request)

    def _write(self, request, match):
        if match.view_name in PROVIDER_INGRESS_ROUTES:
            # Signature validation and durable receipts are deployment operations.
            # In particular, sender-level STOP must not wait for a tenant freeze.
            # An outer tenant/unscoped lock here would invert the processor's
            # sender/cutover/source lock order. Tenant status/proof application
            # remains protected by its own inner tenant_write transaction.
            return self.get_response(request)
        try:
            declaration = declaration_for(match, request.method)
            bulk = declaration is not None and declaration.resolver == "bulk"
            targets, recognized = (set(), True) if bulk else _http_route_targets(request, match)
            if not bulk and is_tenant_write(declaration, request.method) and tenant_target_absent(
                request, match, declaration, targets,
            ):
                return self._refuse_before_dispatch(request, match, (), None)
            makerspace_ids = () if bulk else _makerspace_ids(request, match, targets, recognized)
        except SourceMigrationGateUnavailable as exc:
            return self._refuse_before_dispatch(request, match, (), exc)
        if targets:
            request.source_gate_tenant_targets = frozenset(targets)
        from apps.space_controls import machine_stops, personal_rights, superadmin_bypass
        from apps.space_controls.write_policy import http_context
        bypass = superadmin_bypass.for_request(request, match.url_name or "")
        with (http_context(request.path_info, match.url_name or ""), superadmin_bypass.scope(bypass),
              machine_stops.http_context(request, match.url_name or ""),
              personal_rights.http_context(request, match.url_name or "")):
            if bulk:
                # Bulk views take tenant locks after authenticated per-row admission.
                mark_dispatched()
                return self.get_response(request)
            return self._dispatch(request, match, makerspace_ids)

    def _dispatch(self, request, match, makerspace_ids):
        try:
            refusal_exempt = move_download(match) or (match.view_name in HTTP_EXEMPTIONS and match.view_name not in MUTATING_READS)
            if match.view_name in SELF_LOCKING_HTTP_ROUTES:
                # The view takes the exclusive gate lock itself; a request-scoped shared hold would self-deadlock it.
                mark_dispatched()
                return self.get_response(request)
            with download_permit(match), ExitStack() as locks:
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
            if hasattr(match.func, "cls") or api_route(match.route or ""):
                return self._refuse_before_dispatch(request, match, makerspace_ids, exc)
            return _locked_response(_lifecycle_refusal(exc, makerspace_ids))
        except SourceMigrationGateUnavailable as exc:
            return self._refuse_before_dispatch(request, match, (), exc)

    def _refuse_before_dispatch(self, request, match, targets, exc):
        # A technician bearer must go through the same admission as a missing link.
        if match.view_name == "public-technician-opt-in":
            targets, exc = (), None
        elif isinstance(exc, SourceMigrationGateUnavailable):
            return _unavailable_response(exc)
        request.source_gate_refusal = (targets, _lifecycle_refusal(exc, targets) if exc is not None else None)
        return self.get_response(request)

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
            match = getattr(request, "resolver_match", None)
            original = getattr(exception, "admission_request", None)
            if getattr(match, "view_name", None) == "public-technician-opt-in":
                return _api_refusal(request, match, (), None, original=original)
            if isinstance(exception, SourceMigrationGateUnavailable):
                return _unavailable_response(exception)
            if original is not None and match is not None and hasattr(match.func, "cls"):
                targets, recognized = _http_route_targets(original, match)
                targets = _makerspace_ids(original, match, targets, recognized)
                return _api_refusal(request, match, targets, _lifecycle_refusal(exception, targets),
                                    original=original)
            if match is not None and exception.code == SourceMigrationGateClosed.code:
                targets, recognized = authoritative_route_resolution(request)
                exception = _lifecycle_refusal(exception, _makerspace_ids(request, match, targets, recognized))
            return _locked_response(exception, getattr(match, "view_name", ""))
        except SourceMigrationGateUnavailable as exc:
            return _unavailable_response(exc)


class SourceMigrationRefusalMiddleware:
    """Render pre-dispatch refusals after the sign-in IP guard has checked the request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        refusal = getattr(request, "source_gate_refusal", None)
        if refusal is None:
            return None
        targets, exc = refusal
        return _api_refusal(request, request.resolver_match, targets, exc)


def _api_refusal(request, match, targets, exc, *, original=None):
    if not hasattr(match.func, "cls"):
        from rest_framework.exceptions import NotFound

        return JsonResponse({"detail": str(NotFound.default_detail), "code": "not_found"}, status=404)
    from apps.payments.unbooked_refused import reporting_locked_response as locked_api_response

    try:
        return locked_api_response(request, match, targets, exc, _lock_payload(exc, match.view_name) if exc else None,
                                   original=original)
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


def _http_route_targets(request, match):
    """Resolve ownership from this operation's declared selector."""
    if getattr(match, "route", None) is not None:
        declaration = declaration_for(match, request.method)
        if declaration is not None and declaration.tenant_scoped:
            return resolve_tenant_targets(request, match, declaration), True
    # Non-API writers (in particular /control/) retain their original boundary.
    targets, recognized = authoritative_route_resolution(request)
    if recognized:
        return targets, True
    from apps.apiclients import scope_registry

    entry = scope_registry.lookup(match.view_name, request.method)
    if entry is None or entry.target_mode == scope_registry.TARGET_GLOBAL:
        return set(), False
    target, resolved = scope_registry.resolve_target(request, entry)
    target_id = getattr(target, "pk", None)
    return ({target_id} if resolved and target_id is not None else set()), True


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
            ).exclude(lifecycle_state=Makerspace.LifecycleState.ABORTED).values_list("pk", flat=True).first()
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


def _lock_payload(exc, view_name=""):
    payload = {"detail": refusal_detail(exc, view_name), "code": exc.code}
    if getattr(exc, "purpose", None):
        payload["purpose"] = exc.purpose
    return payload


def _locked_response(exc, view_name=""):
    return JsonResponse(_lock_payload(exc, view_name), status=423)


def _unavailable_response(exc):
    return JsonResponse({"detail": str(exc), "code": exc.code}, status=503)
