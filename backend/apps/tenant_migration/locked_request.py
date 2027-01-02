"""Run the admission part of a locked API request without calling its handler."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from django.utils.translation import get_language
from rest_framework.exceptions import (
    APIException, MethodNotAllowed, NotFound, ParseError, UnsupportedMediaType, ValidationError,
)
from rest_framework.request import Empty
from rest_framework.response import Response

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import REPLAY_TOKEN_ROUTES
from apps.makerspaces.servability import public_availability_queryset, servable_queryset
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.hidden_space_caller import (
    insider_of_paused_object, reads_one_object, reads_paused_object, stands_for,
)
from apps.tenant_migration.http_tenant_authority import check_action_authority
from apps.tenant_migration.http_tenant_protocols import (
    STATION_PIN_ROUTES, admits_station_pin, may_read_paused, missing_answer, paused_member_route,
)
from apps.tenant_migration.http_tenant_registry import DEVICE_NOTICE_ROUTES, is_tenant_write, supports_notice
from apps.tenant_migration.http_tenant_resolution import declaration_for
from apps.tenant_migration.http_tenant_write_authority import write_authority
from apps.tenant_migration.locked_authentication import (
    PERSON_AUTHENTICATORS, LockedJWTAuthentication, PersonCredentialProbe,
    check_native_notice_scope, has_tenant_wide_authority, probe_binding,
)
from apps.tenant_migration.locked_targets import (
    ENROLLMENT_ROUTES, QR_CREATION_ROUTES, ROUTE_REFUSALS,
    check_route_refusal, missing_target, validate_qr_input,
)
from apps.tenant_rls.context import bind
from config.locale_resolution import SYSTEM, apply as apply_locale

LOCK_CODES = frozenset({"space_read_only", "tenant_migration_quiesced"})
BULK_IMPORT_ROUTES = frozenset({
    "inventory-import-apply", "inventory-import-jobs", "inventory-import-preview", "inventory-import-sheet",
})
OTHER_AUTHORITY_CHECKS = {
    "admin-inventory", "admin-inventory-detail", "admin-makerspace", "evidence-upload-url",
    "member-volunteer-hours", "qr-resolve", "stocktakes",
} | QR_CREATION_ROUTES


def _check_target_authority(view, name, targets):
    """Reuse the read-only guards of writers whose authority is checked in their handlers."""
    if name not in BULK_IMPORT_ROUTES | OTHER_AUTHORITY_CHECKS:
        return
    if len(targets) != 1:
        raise NotFound()
    makerspace_id, = targets
    request = view.request

    if name in BULK_IMPORT_ROUTES:
        from apps.admin_api.views_bulk import _authorized_makerspace
        _authorized_makerspace(request, makerspace_id)
    elif name in {"admin-makerspace", "admin-inventory-detail"}:
        view.get_object()  # The view's scoped lookup also runs its object permission.
    elif name == "qr-resolve":
        view.resolve_target(request)
    elif name == "member-volunteer-hours":
        from apps.makerspaces.views_community_member import _space
        from apps.makerspaces.volunteer_hours import _require_member
        space = _space(request.user, makerspace_id, "volunteer_credit")
        _require_member(space, request.user)
    elif name in QR_CREATION_ROUTES:
        from apps.accounts.rbac import Action
        from apps.admin_api.permissions import require_action
        from apps.boxes.access import makerspace_for_action
        from apps.makerspaces.guards import require_module

        data = validate_qr_input(view, name)
        makerspace = makerspace_for_action(request.user, Action.MANAGE_QR, makerspace_id)
        require_module(makerspace, "qr_management")
        if name == "qr-external-assign":
            if data.get("create_product") or data.get("create_asset"):
                require_module(makerspace, "staff_admin")
                require_action(request.user, Action.EDIT_INVENTORY, makerspace_id)
            if data.get("asset_id") or data.get("create_asset"):
                require_module(makerspace, "asset_units")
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


def _prepare_view(raw_request, match, credentials, *, original=None, data=Empty, paused_targets=()):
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
        # DRF has already consumed the input stream. Reuse the parsed payload,
        # with only the target field changed for a body-addressed miss.
        request._data, request._files = original._data, original._files
        request._full_data = original._full_data if data is Empty else data
    elif data is not Empty:
        request._full_data = data
    authenticators = []
    for authenticator in request.authenticators:
        if type(authenticator) in PERSON_AUTHENTICATORS:
            authenticator = PersonCredentialProbe(authenticator, credentials)
        elif type(authenticator) is SpaceWorksJWTAuthentication:
            authenticator = LockedJWTAuthentication(paused_targets)
        # SessionAuthentication and DRF's ForcedAuthentication keep their own checks.
        authenticators.append(authenticator)
    request.authenticators = authenticators
    if getattr(raw_request, "source_gate_throttled", False):
        view.check_throttles = lambda _request: None
    return view


def _admit(view):
    request = view.request
    view.initial(request, *view.args, **view.kwargs)
    if request.method not in view.allowed_methods:
        raise MethodNotAllowed(request.method)


def _finish(view, response):
    view.response = view.finalize_response(view.request, response, *view.args, **view.kwargs)
    return view.response


def locked_api_response(raw_request, match, targets, refusal, payload, *, original=None):
    original_user = raw_request.user
    original_auth = getattr(raw_request, "auth", Empty)

    def restore_identity():
        raw_request.user = original_user
        if original_auth is Empty:
            raw_request.__dict__.pop("auth", None)
        else:
            raw_request.auth = original_auth

    response = None
    try:
        response = _locked_api_response(raw_request, match, targets, refusal, payload, original, restore_identity)
        return response
    finally:
        if response is None:
            restore_identity()


def _locked_api_response(raw_request, match, targets, refusal, payload, original, restore_identity):
    from apps.space_controls.errors import SpaceSuspended
    initial_locale = get_language(), getattr(raw_request, "locale_source", SYSTEM)
    resolved = getattr(original, "resolved_person_credential", None)
    credentials = {}
    if resolved is not None:
        kind, credential = resolved
        credentials[kind] = credential
    actual = None

    def finish_actual(response):
        # A refused tenant never receives session activity or response-side analytics.
        restore_identity()
        raw_request.api_client_signature_verified = False
        return _finish(actual, response)

    lifecycle = refusal is not None and refusal.code not in LOCK_CODES
    declaration = declaration_for(match, raw_request.method)
    download = declaration is not None and declaration.resolver == "download"
    authority = write_authority(match.view_name if match.url_name else match.route, raw_request.method)
    default_conceal = authority is None and is_tenant_write(declaration, raw_request.method)
    allow_notice = default_conceal or supports_notice(declaration, match.view_name, raw_request.method)
    paused_targets = ()
    if lifecycle and refusal.code == SpaceSuspended.code:
        paused_targets = tuple(public_availability_queryset(Makerspace.objects.all()).filter(
            pk__in=targets, lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
        ).values_list("pk", flat=True))
    own_paused = bool(paused_targets) and paused_member_route(match.url_name, raw_request.method)
    # An object's read in a paused space: only its managers and the person it is for are told, decided after sign-in.
    object_read = bool(paused_targets) and reads_one_object(declaration, match, raw_request.method)
    if refusal is not None and (allow_notice or own_paused or object_read) and targets and (
        lifecycle or servable_queryset().filter(pk__in=targets).count() == len(targets)
    ):
        parsed_data = original._full_data if original is not None else Empty
        with bind(probe_binding(raw_request, parsed_data)):
            actual = _prepare_view(
                raw_request, match, credentials, original=original, paused_targets=paused_targets,
            )
            # Defer throttles until choosing an admission, so the same request
            # cannot consume both the actual and the missing target's budgets.
            check_throttles = actual.check_throttles
            actual.check_throttles = lambda _request: None
            admitted = False
            input_error = None
            qr_validation = False
            try:
                _admit(actual)
                if download:
                    admitted = True  # The resolver already validated the live one-use bearer.
                elif match.view_name in STATION_PIN_ROUTES:
                    admitted = admits_station_pin(actual, targets)
                elif match.view_name in ENROLLMENT_ROUTES:
                    from apps.tenant_migration.locked_device import admits_locked_enrollment

                    admitted = not lifecycle and admits_locked_enrollment(actual, targets)
                else:
                    actor = actual.request.user
                    if match.url_name in REPLAY_TOKEN_ROUTES:
                        actor = actual.locked_admission_actor(targets)
                    binding = getattr(actual.request, "credential_makerspace_id", None)
                    if binding is not None and set(targets) != {binding}:
                        raise NotFound()
                    if lifecycle and getattr(actual.request, "person_credential", None) is not None:
                        raise NotFound()
                    if getattr(actual.request, "claim_session", None) is not None:
                        raise NotFound()
                    if not actor.is_authenticated or not stands_for(actor, match, declaration, targets) or (
                            own_paused and not may_read_paused(match.url_name, actor, targets)):
                        raise NotFound()
                    if not (allow_notice or own_paused) and not reads_paused_object(actor, match, declaration, targets):
                        raise NotFound()
                    if paused_targets:
                        check_native_notice_scope(actual.request, actor, targets)
                    if default_conceal and not own_paused and not has_tenant_wide_authority(actor, targets):
                        raise NotFound()
                    qr_validation = match.url_name in QR_CREATION_ROUTES
                    if lifecycle and qr_validation:
                        validate_qr_input(actual, match.url_name)
                    if authority is not None:
                        check_action_authority(authority, actual, targets)
                    elif not lifecycle:
                        _check_target_authority(actual, match.url_name, targets)
                    admitted = True
            except ValidationError as exc:
                if qr_validation:
                    admitted, input_error = True, exc
            except (ParseError, UnsupportedMediaType) as exc:
                if not default_conceal:
                    return finish_actual(actual.handle_exception(exc))
            except SourceMigrationGateClosed as exc:
                if exc.code == refusal.code and exc.code in LOCK_CODES and match.view_name in DEVICE_NOTICE_ROUTES:
                    from apps.tenant_migration.locked_device import admits_locked_device

                    admitted = admits_locked_device(actual, targets)
            except (APIException, Http404, DjangoPermissionDenied):
                admitted = object_read and insider_of_paused_object(actual.request, match, declaration, targets)
            if admitted:
                try:
                    check_throttles(actual.request)
                    if input_error is not None:
                        raise input_error
                    if not lifecycle and match.url_name in ROUTE_REFUSALS:
                        check_route_refusal(actual, match.url_name)
                except (APIException, Http404, DjangoPermissionDenied) as exc:
                    return finish_actual(actual.handle_exception(exc))
                return finish_actual(Response(payload, status=423))

    parsed = actual.request if actual else original
    missing, data = (match, Empty) if refusal is None else missing_target(raw_request, match, parsed)
    raw_request._source_gate_concealed = refusal is not None
    restore_identity()
    apply_locale(raw_request, *initial_locale)
    raw_request.api_client_signature_verified = False
    raw_request.resolver_match = missing
    raw_request._source_gate_missing_target = True
    try:
        view = _prepare_view(raw_request, missing, credentials, original=parsed, data=data)
        with bind(probe_binding(raw_request, data)):
            try:
                _admit(view)
                paused = lifecycle and refusal.code == SpaceSuspended.code
                return _finish(view, missing_answer(view, match, missing, paused=paused))
            except SourceMigrationGateClosed:
                return _finish(view, view.handle_exception(NotFound()))
            except (APIException, Http404, DjangoPermissionDenied) as exc:
                return _finish(view, view.handle_exception(exc))
    finally:
        restore_identity()
        del raw_request._source_gate_missing_target
        raw_request.resolver_match = match
