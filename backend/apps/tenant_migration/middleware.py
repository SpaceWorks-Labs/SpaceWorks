from contextlib import ExitStack

from django.http import HttpResponse, JsonResponse
from django.urls import Resolver404, resolve

from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.origin_scope_routes import authoritative_route_resolution
from apps.makerspaces.servability import servable_queryset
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
from apps.tenant_migration.gate_runtime import boundary_tenant_write
from apps.space_controls.superadmin_bypass import mark_dispatched


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
DELEGATED_LOCK_CODES = frozenset({"space_read_only", "tenant_migration_quiesced"})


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
        makerspace_ids = _makerspace_ids(request, match)
        from apps.space_controls import superadmin_bypass
        from apps.space_controls.write_policy import http_context
        bypass = superadmin_bypass.for_request(request, match.url_name or "")
        with http_context(request.path_info, match.url_name or ""), superadmin_bypass.scope(bypass):
            return self._dispatch(request, match, makerspace_ids)

    def _dispatch(self, request, match, makerspace_ids):
        try:
            refusal_exempt = match.view_name in HTTP_EXEMPTIONS
            if match.view_name in SELF_LOCKING_HTTP_ROUTES:
                # The view takes the exclusive gate lock itself; a request-scoped shared hold would self-deadlock it.
                mark_dispatched()
                return self.get_response(request)
            if makerspace_ids:
                with ExitStack() as locks:
                    lock = shared_boundary if refusal_exempt else boundary_tenant_write
                    for makerspace_id in makerspace_ids:
                        locks.enter_context(lock(makerspace_id))
                    mark_dispatched()
                    return self.get_response(request)
            with unscoped_writer_shared_boundary():
                mark_dispatched()
                return self.get_response(request)
        except SourceMigrationGateClosed as exc:
            return _concealed_from(request, makerspace_ids, exc) or _locked_response(exc)
        except SourceMigrationGateUnavailable as exc:
            return _unavailable_response(exc)

    def process_exception(self, request, exception):
        """Render refusals raised after authentication resolves the tenant."""
        if isinstance(exception, SourceMigrationGateClosed):
            return _locked_response(exception)
        if isinstance(exception, SourceMigrationGateUnavailable):
            return _unavailable_response(exception)
        return None


def _makerspace_ids(request, match):
    selected = getattr(request, "selected_makerspace_id", None)
    if selected is not None:
        return (selected,)

    # Gate resolution is advisory: failures fall through to an unscoped lock. The
    # middleware must never decide whether a route exists or who may call it.
    targets, route_recognized = authoritative_route_resolution(request)
    if targets:
        return tuple(sorted(targets))

    identifier = match.kwargs.get("makerspace_slug")
    if identifier is not None:
        makerspace_id = _public_identifier_makerspace_id(identifier)
        return (makerspace_id,) if makerspace_id is not None else ()

    public_code = match.kwargs.get("public_code")
    if public_code is not None:
        try:
            makerspace_id = Makerspace.objects.filter(
                public_code__iexact=str(public_code or ""),
                lifecycle_state=Makerspace.LifecycleState.ACTIVE,
            ).values_list("pk", flat=True).first()
        except Exception:
            makerspace_id = None
        return (makerspace_id,) if makerspace_id is not None else ()
    if route_recognized:
        # A known object/path route that did not resolve must retain the view's own
        # 404/403 outcome. Neither Origin nor X-Makerspace-Id may substitute a lock.
        return ()

    try:
        origin_scope = origin_scoped_makerspace_id(request)
    except Exception:
        origin_scope = None
    if isinstance(origin_scope, int):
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


class _DelegatedLockAuthentication:
    """Use the delegated credential only for the lock response's standing check."""

    def __init__(self, authenticator, makerspace_ids):
        self.authenticator = authenticator
        self.makerspace_ids = makerspace_ids

    def authenticate(self, request):
        actor = self.authenticator.bare_user(request, self.makerspace_ids)
        return (actor, None) if actor is not None else None


def _concealed_from(request, makerspace_ids, refusal):
    """The response that hides a locked space from a caller with no standing in it, or None (CEN-AE defect 2, decision 1081(2)).

    The lock is taken before the view authenticates, so a suspended, read-only or frozen pk-addressed space used to answer 423 where a
    missing one answered 404 -- an existence oracle. Only the space's own members, staff and grant holders need to learn it is locked;
    an outsider or an anonymous caller gets the missing space's 404. The caller is resolved exactly as the view would resolve it (the
    view's own authenticators: session, token, forced auth); an authentication failure (bad token, CSRF) answers as the view would, which
    is the same for a real and a missing space. Standing comes from membership, organization and grant ROWS, never the action set that
    the lock empties. Routes not addressed by the numeric path id keep the 423: a public slug names a public space.
    """
    match = getattr(request, "resolver_match", None)
    if not makerspace_ids or "makerspace_id" not in (getattr(match, "kwargs", None) or {}):
        return None
    from rest_framework.exceptions import APIException
    from rest_framework.renderers import JSONRenderer
    from rest_framework.request import Request
    from rest_framework.views import APIView
    from apps.apiclients.person_auth import OAuthPersonAuthentication, PersonalAccessTokenAuthentication
    callback = match.func
    view_class = getattr(callback, "cls", APIView)
    try:
        view = view_class(**getattr(callback, "initkwargs", {}))
        view.args, view.kwargs = match.args, match.kwargs
        authenticators = view.get_authenticators()
        if refusal.code in DELEGATED_LOCK_CODES:
            authenticators = [
                _DelegatedLockAuthentication(authenticator, makerspace_ids)
                if type(authenticator) in (PersonalAccessTokenAuthentication, OAuthPersonAuthentication)
                else authenticator
                for authenticator in authenticators
            ]
        # The view's parsers too: an authenticator may read the body (signed API clients), and a Request with no parsers answers 415.
        drf_request = Request(request, authenticators=authenticators, parsers=view.get_parsers(),
                              parser_context=view.get_parser_context(request))
        view.request = drf_request
        try:
            actor = drf_request.user
        except (SourceMigrationGateClosed, SourceMigrationGateUnavailable):
            actor = _bare_jwt_user(authenticators, drf_request)
            if actor is None:
                return _not_found_response()
        except APIException as failure:
            # The existing JWT standing check also covers refusals from its route policy.
            actor = _bare_jwt_user(authenticators, drf_request)
            if actor is None:
                response = view.handle_exception(failure)
                response.headers["Content-Type"] = "application/json"
                return HttpResponse(JSONRenderer().render(response.data), status=response.status_code,
                                    headers=response.headers)
    except Exception:  # noqa: BLE001 -- an unverifiable caller has no standing
        return _not_found_response()
    if actor is None or not getattr(actor, "is_authenticated", False):
        return _not_found_response()
    return None if all(_has_row_standing(actor, makerspace_id) for makerspace_id in makerspace_ids) else _not_found_response()


def _bare_jwt_user(authenticators, request):
    """Resolve the JWT identity for the existing lock standing check."""
    from rest_framework_simplejwt.authentication import JWTAuthentication
    for authenticator in authenticators:
        if isinstance(authenticator, JWTAuthentication):
            try:
                found = JWTAuthentication.authenticate(authenticator, request)
            except Exception:  # noqa: BLE001
                return None
            if found:
                return found[0]
    return None


def _has_row_standing(actor, makerspace_id):
    """Member, staff, organization member or grant holder of this space, whatever its lock state (rows, not rbac's action set)."""
    if getattr(actor, "is_superuser", False) or getattr(actor, "account_kind", None) == "platform":
        return True
    from apps.makerspaces.models import MakerspaceMembership
    if MakerspaceMembership._base_manager.filter(makerspace_id=makerspace_id, user_id=actor.pk, status="active").exists():  # both tracks
        return True
    from apps.organizations.models import OrganizationMembership
    if OrganizationMembership.objects.filter(user_id=actor.pk, status="active",
                                             organization__makerspace_links__makerspace_id=makerspace_id).exists():
        return True
    from apps.makerspaces.resource_grant_sources import has_authority
    return has_authority(actor, makerspace_ids=[makerspace_id])


def _not_found_response():
    from rest_framework.exceptions import NotFound
    return JsonResponse({"detail": str(NotFound.default_detail), "code": NotFound.default_code}, status=404,
                        json_dumps_params={"separators": (",", ":"), "ensure_ascii": False})


def _locked_response(exc):
    payload = {"detail": str(exc), "code": exc.code}
    if getattr(exc, "purpose", None):
        payload["purpose"] = exc.purpose
    return JsonResponse(payload, status=423)


def _unavailable_response(exc):
    return JsonResponse({"detail": str(exc), "code": exc.code}, status=503)
