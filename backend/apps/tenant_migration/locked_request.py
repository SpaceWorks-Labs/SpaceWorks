"""Run the admission part of a locked API request without calling its handler."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework.exceptions import (
    APIException, MethodNotAllowed, NotFound, ParseError, PermissionDenied, Throttled, UnsupportedMediaType,
)
from rest_framework.request import Empty
from rest_framework.response import Response

from apps.accounts.authentication import SpaceWorksJWTAuthentication
from apps.accounts.authentication_device import staff_grant_matches_targets
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.origin_scope_routes import REPLAY_TOKEN_ROUTES
from apps.makerspaces.servability import public_availability_queryset, servable_queryset
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.locked_authentication import (
    PERSON_AUTHENTICATORS, LockedJWTAuthentication, PersonCredentialProbe,
)
from apps.tenant_migration.locked_targets import (
    ENROLLMENT_ROUTES, ROUTE_REFUSALS, check_route_refusal, missing_target, refuse_missing_target,
)
from apps.tenant_rls.boundary import request_binding
from apps.tenant_rls.context import bind


LOCK_CODES = frozenset({"space_read_only", "tenant_migration_quiesced"})
BULK_IMPORT_ROUTES = frozenset({
    "inventory-import-apply", "inventory-import-jobs", "inventory-import-preview", "inventory-import-sheet",
})
QR_CREATION_ROUTES = {"qr-boxes", "qr-containers", "qr-tools", "qr-external-assign"}
OTHER_AUTHORITY_CHECKS = {
    "admin-inventory", "admin-inventory-detail", "admin-makerspace", "evidence-upload-url",
    "member-volunteer-hours", "stocktakes",
} | QR_CREATION_ROUTES


def _has_row_standing(actor, makerspace_id):
    """Member, staff, organization member or grant holder of this space, whatever its lock state (rows, not rbac's action set)."""
    if getattr(actor, "is_superuser", False) or getattr(actor, "account_kind", None) == "platform":
        return True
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
    elif name in QR_CREATION_ROUTES:
        from apps.accounts.rbac import Action
        from apps.admin_api.permissions import require_action
        from apps.boxes.access import makerspace_for_action
        from apps.makerspaces.guards import require_module

        makerspace = makerspace_for_action(request.user, Action.MANAGE_QR, makerspace_id)
        require_module(makerspace, "qr_management")
        if name == "qr-external-assign":
            if request.data.get("create_product") or request.data.get("create_asset"):
                require_module(makerspace, "staff_admin")
                require_action(request.user, Action.EDIT_INVENTORY, makerspace_id)
            if request.data.get("asset_id") or request.data.get("create_asset"):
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
    authenticators = []
    for authenticator in request.authenticators:
        if type(authenticator) in PERSON_AUTHENTICATORS:
            authenticator = PersonCredentialProbe(authenticator, credentials)
        elif type(authenticator) is SpaceWorksJWTAuthentication:
            authenticator = LockedJWTAuthentication(paused_targets)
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


def _finish_refusal(view, exc):
    # Only the admission chosen for the response records session/credential use.
    authenticator = getattr(view.request, "_authenticator", None)
    if isinstance(authenticator, (LockedJWTAuthentication, PersonCredentialProbe)):
        try:
            authenticator.record_activity(view.request)
        except APIException as failure:
            exc = failure
    return _finish(view, view.handle_exception(exc))


def _probe_binding(raw_request, parsed=Empty):
    if parsed is Empty:
        return request_binding(raw_request)
    # Bind using the already-parsed target and the raw request's identity.
    # Reading .user on a DRF Request would start authentication again.
    original_data = getattr(raw_request, "data", Empty)
    raw_request.data = parsed
    try:
        return request_binding(raw_request)
    finally:
        if original_data is Empty:
            del raw_request.data
        else:
            raw_request.data = original_data


def _check_native_notice_scope(request, actor, targets):
    grant = getattr(request, "validated_native_grant", None)
    if grant is None:
        return
    selected = getattr(request, "selected_makerspace_id", None)
    if selected is not None and set(targets) != {selected}:
        raise NotFound()
    if staff_grant_matches_targets(grant, targets):
        return
    if grant.authority == "member" and all(
        MakerspaceMembership.track_manager(MakerspaceMembership.Track.COMMUNITY).filter(
            user=actor, makerspace_id=target, status="active").exists()
        for target in targets
    ):
        return
    raise NotFound()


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
        if response is None or response.status_code == 423:
            restore_identity()
        if response is not None and response.status_code == 423:
            # Response-side analytics also recognizes verified signed API clients.
            raw_request.api_client_signature_verified = False


def _locked_api_response(raw_request, match, targets, refusal, payload, original, restore_identity):
    from apps.space_controls.errors import SpaceSuspended

    resolved = getattr(original, "resolved_person_credential", None)
    credentials = {}
    if resolved is not None:
        kind, credential = resolved
        credentials[kind] = credential
    actual = None
    lifecycle = refusal.code not in LOCK_CODES
    paused_targets = ()
    if refusal.code == SpaceSuspended.code:
        paused_targets = tuple(public_availability_queryset(Makerspace.objects.all()).filter(
            pk__in=targets, lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
        ).values_list("pk", flat=True))
    if targets and (lifecycle or servable_queryset().filter(pk__in=targets).count() == len(targets)):
        parsed_data = original._full_data if original is not None else Empty
        with bind(_probe_binding(raw_request, parsed_data)):
            actual = _prepare_view(
                raw_request, match, credentials, original=original, paused_targets=paused_targets,
            )
            # Defer throttles until choosing an admission, so the same request
            # cannot consume both the actual and the missing target's budgets.
            check_throttles = actual.check_throttles
            actual.check_throttles = lambda _request: None
            admitted = False
            try:
                _admit(actual)
                if match.view_name in ENROLLMENT_ROUTES:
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
                    if not actor.is_authenticated or not all(_has_row_standing(actor, target) for target in targets):
                        raise NotFound()
                    if paused_targets:
                        _check_native_notice_scope(actual.request, actor, targets)
                    if not lifecycle and match.url_name in BULK_IMPORT_ROUTES | OTHER_AUTHORITY_CHECKS:
                        _check_target_authority(actual, match.url_name, targets)
                    admitted = True
            except (ParseError, UnsupportedMediaType) as exc:
                return _finish_refusal(actual, exc)
            except SourceMigrationGateClosed as exc:
                if exc.code == refusal.code == SourceMigrationGateClosed.code and (
                    match.view_name, raw_request.method,
                ) == ("devices:device-label-command-result", "POST"):
                    from apps.tenant_migration.locked_device import admits_locked_label_result

                    admitted = admits_locked_label_result(actual, targets)
            except (APIException, Http404, DjangoPermissionDenied):
                pass
            if admitted:
                try:
                    check_throttles(actual.request)
                    if not lifecycle and match.url_name in ROUTE_REFUSALS:
                        check_route_refusal(actual, match.url_name)
                except Throttled as exc:
                    # The selected locked admission spends its throttle budget without
                    # committing the probe's session activity to the locked space.
                    return _finish(actual, actual.handle_exception(exc))
                except (APIException, Http404, DjangoPermissionDenied) as exc:
                    return _finish_refusal(actual, exc)
                return _finish(actual, Response(payload, status=423))

    parsed = actual.request if actual else original
    missing, data = missing_target(raw_request, match, parsed)
    restore_identity()
    raw_request.resolver_match = missing
    try:
        view = _prepare_view(raw_request, missing, credentials, original=parsed, data=data)
        with bind(_probe_binding(raw_request, data)):
            try:
                _admit(view)
                refuse_missing_target(view, match.url_name)
            except SourceMigrationGateClosed:
                return _finish_refusal(view, NotFound())
            except (APIException, Http404, DjangoPermissionDenied) as exc:
                return _finish_refusal(view, exc)
    finally:
        raw_request.resolver_match = match
