"""Run the admission part of a locked API request without calling its handler."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.urls import ResolverMatch
from rest_framework.exceptions import APIException, MethodNotAllowed, NotFound, ParseError, UnsupportedMediaType
from rest_framework.request import Empty
from rest_framework.response import Response

from apps.accounts.authentication import VERIFICATION_ONLY_SURFACE, SpaceWorksJWTAuthentication
from apps.apiclients.person_auth import (
    OAuthPersonAuthentication,
    PersonalAccessTokenAuthentication,
    admit_person,
)
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import MAKERSPACE_KWARG_ROUTES, authoritative_route_resolution
from apps.makerspaces.servability import servable_queryset
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_rls.boundary import request_binding
from apps.tenant_rls.context import bind


LOCK_CODES = frozenset({"space_read_only", "tenant_migration_quiesced"})
PERSON_AUTHENTICATORS = (PersonalAccessTokenAuthentication, OAuthPersonAuthentication)
BULK_IMPORT_ROUTES = frozenset({
    "inventory-import-apply", "inventory-import-jobs", "inventory-import-preview", "inventory-import-sheet",
})
OTHER_AUTHORITY_CHECKS = {
    "admin-inventory", "admin-inventory-detail", "admin-makerspace", "evidence-upload-url",
    "member-volunteer-hours", "stocktakes",
}


class PersonCredentialProbe:
    def __init__(self, authenticator, credentials, *, conceal=False):
        self.authenticator = authenticator
        self.credentials = credentials
        self.conceal = conceal

    def authenticate(self, request):
        kind = type(self.authenticator)
        if kind not in self.credentials:
            try:
                self.credentials[kind] = self.authenticator.bare_user(request)
            except APIException as exc:
                self.credentials[kind] = exc
        resolved = self.credentials[kind]
        if isinstance(resolved, APIException):
            raise resolved
        if resolved is None:
            return None
        if self.conceal:
            raise NotFound()
        user, credential, claims, scopes, makerspace_id = resolved
        admit_person(request, user, claims, scopes, makerspace_id, check_source_gate=False)
        request.person_credential = credential
        request.credential_makerspace_id = makerspace_id
        return user, credential

    def authenticate_header(self, request):
        return self.authenticator.authenticate_header(request)


class LockedJWTAuthentication(SpaceWorksJWTAuthentication):
    """Validate a JWT for a response from a boundary that has already refused the write."""

    principal = None
    paused_targets = ()

    def get_user(self, token):
        user = super().get_user(token)
        self.principal = (user, token)
        return user

    def authenticate(self, request):
        from apps.makerspaces.handle_gate import assert_handle_chosen

        try:
            return super().authenticate(request)
        except NotFound:
            if not self.paused_targets or self.principal is None:
                raise
            from apps.tenant_migration.middleware import admit_paused_staff_notice
            return admit_paused_staff_notice(request, self.principal, self.paused_targets)
        except SourceMigrationGateClosed:
            if self.principal is None:
                raise NotFound() from None
            user, token = self.principal
            grant = getattr(request, "device_grant", None)
            if grant is not None and grant.authority != "member":
                from apps.accounts.native_event_grants import session_authority_for
                request.session_authority = session_authority_for(grant)
            else:
                surface = token["surface"]
                if user.self_registered_at is not None and user.email_verified_at is None:
                    surface = VERIFICATION_ONLY_SURFACE
                elif surface == VERIFICATION_ONLY_SURFACE:
                    surface = "member"
                request.session_authority = surface
            assert_handle_chosen(request, user)
            return self.principal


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


def _check_target_authority(view, name, targets):
    """Reuse the read-only guards of writers whose authority is checked in their handlers."""
    if len(targets) != 1:
        raise NotFound()
    makerspace_id, = targets
    request = view.request

    if name in BULK_IMPORT_ROUTES:
        from apps.admin_api.views_bulk import _authorized_makerspace
        _authorized_makerspace(request, makerspace_id)
    elif name in {"admin-makerspace", "admin-inventory-detail"}:
        view.get_object()  # The view's scoped lookup also runs its object permission.
    elif name == "member-volunteer-hours":
        from apps.makerspaces.views_community_member import _space
        from apps.makerspaces.volunteer_hours import _require_member
        space = _space(request.user, makerspace_id, "volunteer_credit")
        _require_member(space, request.user)
    elif name in {"admin-inventory", "stocktakes", "evidence-upload-url"}:
        from apps.accounts import rbac
        from apps.admin_api.permissions import require_action
        from apps.makerspaces.guards import require_module
        if name == "evidence-upload-url":
            # The DRF permission has already required UPLOAD_EVIDENCE.
            require_module(makerspace_id, "evidence_uploads")
        else:
            require_module(makerspace_id, "stocktake" if name == "stocktakes" else "public_inventory")
            require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)


def _missing_match(request, match):
    """Use a nonexistent path target for the same route's admission checks."""
    # Start at the end of the signed int range used by the source gate. Check
    # both direct tenant targets and object ownership before using the match.
    candidate = 2**31 - 1
    previous_targets = None
    captured = match.captured_kwargs or {}
    tenant_keys = {
        "makerspace_id", "makerspace_pk", "makerspace_slug", "public_code",
        MAKERSPACE_KWARG_ROUTES.get(match.url_name),
    }
    if match.url_name == "admin-makerspace":
        tenant_keys.add("pk")
    replaced_keys = tenant_keys.intersection(captured) or captured.keys()
    try:
        while True:
            missing_captures = dict(captured)
            for name in replaced_keys:
                value = captured[name]
                if isinstance(value, int):
                    missing_captures[name] = candidate
                elif isinstance(value, str) and value.isdecimal():
                    missing_captures[name] = str(candidate)
                else:
                    missing_captures[name] = ""
            kwargs = {**match.kwargs, **missing_captures, **(match.extra_kwargs or {})}
            missing = ResolverMatch(
                match.func, match.args, kwargs, match.url_name, match.app_names,
                match.namespaces, match.route, captured_kwargs=missing_captures, extra_kwargs=match.extra_kwargs,
            )
            request.resolver_match = missing
            targets, _recognized = authoritative_route_resolution(request)
            if not captured or (
                not targets - {candidate} and not Makerspace.objects.filter(pk=candidate).exists()
            ):
                return missing
            # Some recognized routes also derive targets independently of path
            # captures. Swapping a path argument cannot conceal those targets.
            if candidate != 2**31 - 1 and targets == previous_targets:
                return missing
            previous_targets = targets
            candidate -= 1
    finally:
        request.resolver_match = match


def _prepare_view(raw_request, match, credentials, *, original=None, locked=False, lifecycle=False, paused_targets=()):
    callback = match.func
    view = callback.cls(**callback.initkwargs)
    actions = getattr(callback, "actions", None)
    if actions is None:
        view.setup(raw_request, *match.args, **match.kwargs)
    else:
        # ViewSetMixin.as_view binds router actions before initialize_request sets
        # view.action. It does not go through Django View.setup.
        view.action_map = dict(actions)
        if "get" in view.action_map:
            view.action_map.setdefault("head", view.action_map["get"])
        for method, action in view.action_map.items():
            setattr(view, method, getattr(view, action))
        view.request, view.args, view.kwargs = raw_request, match.args, match.kwargs
    request = view.initialize_request(raw_request, *match.args, **match.kwargs)
    view.request = request
    view.headers = view.default_response_headers
    if original is not None and original._full_data is not Empty:
        # DRF has already consumed the input stream. Both checks use the same payload.
        request._data, request._files, request._full_data = original._data, original._files, original._full_data
    authenticators = []
    for authenticator in request.authenticators:
        if type(authenticator) in PERSON_AUTHENTICATORS:
            authenticator = PersonCredentialProbe(authenticator, credentials, conceal=lifecycle)
        elif locked and type(authenticator) is SpaceWorksJWTAuthentication:
            authenticator = LockedJWTAuthentication()
            authenticator.paused_targets = paused_targets
        # SessionAuthentication and DRF's ForcedAuthentication keep their own checks.
        authenticators.append(authenticator)
    request.authenticators = authenticators
    return view


def _admit(view):
    request = view.request
    view.initial(request, *view.args, **view.kwargs)
    if request.method not in view.allowed_methods:
        raise MethodNotAllowed(request.method)


def _finish(view, response):
    view.response = view.finalize_response(view.request, response, *view.args, **view.kwargs)
    return view.response


def locked_api_response(raw_request, match, targets, refusal, payload):
    from apps.space_controls.errors import SpaceSuspended

    credentials = {}
    original_user = raw_request.user
    original_auth = getattr(raw_request, "auth", Empty)
    actual = None
    lifecycle = refusal.code not in LOCK_CODES
    if targets and (lifecycle or servable_queryset().filter(pk__in=targets).count() == len(targets)):
        with bind(request_binding(raw_request)):
            paused_targets = targets if refusal.code == SpaceSuspended.code else ()
            actual = _prepare_view(
                raw_request, match, credentials, locked=True, lifecycle=lifecycle, paused_targets=paused_targets,
            )
            # Only the missing-route response spends a view throttle. Credential
            # validation spends its own budget once across both admissions.
            actual.check_throttles = lambda _request: None
            try:
                _admit(actual)
                actor = actual.request.user
                binding = getattr(actual.request, "credential_makerspace_id", None)
                if binding is not None and set(targets) != {binding}:
                    raise NotFound()
                if not actor.is_authenticated or not all(_has_row_standing(actor, target) for target in targets):
                    raise NotFound()
                if not lifecycle and match.url_name in BULK_IMPORT_ROUTES | OTHER_AUTHORITY_CHECKS:
                    _check_target_authority(actual, match.url_name, targets)
            except (ParseError, UnsupportedMediaType) as exc:
                return _finish(actual, actual.handle_exception(exc))
            except (APIException, Http404, DjangoPermissionDenied):
                pass
            else:
                return _finish(actual, Response(payload, status=423))

    missing = _missing_match(raw_request, match)
    raw_request.user = original_user
    if original_auth is Empty:
        raw_request.__dict__.pop("auth", None)
    else:
        raw_request.auth = original_auth
    raw_request.resolver_match = missing
    try:
        with bind(request_binding(raw_request)):
            view = _prepare_view(raw_request, missing, credentials, original=actual.request if actual else None)
            try:
                _admit(view)
                raise NotFound()
            except SourceMigrationGateClosed:
                return _finish(view, view.handle_exception(NotFound()))
            except (APIException, Http404, DjangoPermissionDenied) as exc:
                return _finish(view, view.handle_exception(exc))
    finally:
        raw_request.resolver_match = match
