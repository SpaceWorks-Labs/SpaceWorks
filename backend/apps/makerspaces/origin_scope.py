from django.utils.translation import gettext
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.origin_scope_routes import (
    QUERY_SCOPED_ROUTES,
    MAKERSPACE_KWARG_ROUTES as _MAKERSPACE_KWARG_ROUTES,  # noqa: F401 - compatibility export
    MODEL_LOOKUPS as _MODEL_LOOKUPS,  # noqa: F401 - compatibility export
    TARGET_SET_LOOKUPS,
    request_route_targets,
)
from apps.makerspaces.platform import makerspace_staff_origins
from apps.makerspaces.servability import servable_q, servable_queryset


NO_STAFF_ORIGIN_SCOPE = object()
AMBIGUOUS_STAFF_ORIGIN_SCOPE = object()


def _origin_candidate(request):
    raw = request.headers.get('Origin') or request.headers.get('Referer', '')
    if not raw:
        return ''
    parts = urlsplit(raw)
    return f'{parts.scheme}://{parts.netloc}' if parts.scheme and parts.netloc else ''


def staff_origin_scope(request):
    origin = _origin_candidate(request)
    if not origin:
        return NO_STAFF_ORIGIN_SCOPE
    if origin in set(settings.PLATFORM_STAFF_ORIGINS):
        return NO_STAFF_ORIGIN_SCOPE
    matches = {
        makerspace.id
        for makerspace in servable_queryset(Makerspace.objects.filter(
            frontend_domain__isnull=False,
        ))
        if origin in makerspace_staff_origins(makerspace)
    }
    if not matches:
        return NO_STAFF_ORIGIN_SCOPE
    if len(matches) > 1:
        return AMBIGUOUS_STAFF_ORIGIN_SCOPE
    return next(iter(matches))


def origin_scoped_makerspace_id(request):
    scope = staff_origin_scope(request)
    if scope not in (NO_STAFF_ORIGIN_SCOPE, AMBIGUOUS_STAFF_ORIGIN_SCOPE):
        return scope
    return getattr(request, 'selected_makerspace_id', None)


def validate_native_makerspace_scope(request, user, grant, *, paused_targets=()):
    raw = request.headers.get('X-Makerspace-Id')
    if raw is None:
        return None
    if not _active_attested_grant(user, grant):
        raise PermissionDenied(
            gettext('Native makerspace selection requires an active device grant.')
        )
    try:
        makerspace_id = int(raw)
    except (TypeError, ValueError) as exc:
        raise PermissionDenied(gettext('Invalid native makerspace selection.')) from exc
    if makerspace_id <= 0 or str(makerspace_id) != str(raw).strip():
        raise PermissionDenied(gettext('Invalid native makerspace selection.'))
    # A staff device grant is a step-up fixed to one tenant and reads the STAFF row
    # there; every other grant is membership-only and reads the community row.
    staff_grant = getattr(grant, 'authority', None) == 'staff'
    if staff_grant and makerspace_id != grant.staff_makerspace_id:
        raise PermissionDenied(gettext('Staff makerspace selection is fixed to the grant tenant.'))

    origin = _origin_candidate(request)
    origin_scope = staff_origin_scope(request)
    if origin:
        if origin_scope in (
            NO_STAFF_ORIGIN_SCOPE,
            AMBIGUOUS_STAFF_ORIGIN_SCOPE,
        ):
            raise PermissionDenied(
                gettext('Browser origin cannot use native makerspace selection.')
            )
        if origin_scope != makerspace_id:
            raise PermissionDenied(
                gettext('Makerspace selection conflicts with browser origin.')
            )

    track = MakerspaceMembership.Track.STAFF if staff_grant else MakerspaceMembership.Track.COMMUNITY
    tenant_scope = servable_q("makerspace")
    if paused_targets and grant.authority in {"staff", "member"}:
        # Used only by the suspension response probe. The route and header
        # still have to identify the same tenant and the active row is required.
        tenant_scope |= Q(
            makerspace_id__in=paused_targets, makerspace__archived_at__isnull=True,
            makerspace__lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
        )
    memberships = MakerspaceMembership.track_manager(track).filter(
        tenant_scope,
        user=user,
        makerspace_id=makerspace_id,
        status='active',
    ).select_related('makerspace', 'assigned_role')
    membership = memberships.first()
    own_charges = False
    if membership is None:
        from .origin_scope_own_charges import admits_own_charge_selection
        # Decision 354: an account-only borrower selects the space only for their own charges.
        own_charges = not staff_grant and getattr(grant, 'authority', 'member') == 'member' and (
            admits_own_charge_selection(request, user, makerspace_id))
        if not own_charges:
            raise PermissionDenied(gettext('Makerspace selection is not available.'))

    from .origin_scope_native_member import member_owned_route_targets
    url_name, targets, invalid, native_route_allowed = member_owned_route_targets(
        request, request_route_targets)  # decision 1112: member-owned watch routes are space-neutral
    if not native_route_allowed:
        from .origin_scope_native_slug import native_slug_targets
        slug = native_slug_targets(request)
        if slug is not None:
            targets, native_route_allowed = targets | slug[0], True
            invalid = invalid or slug[1] or len(targets) > 1
    if not native_route_allowed:
        from .origin_scope_native_staff import native_staff_targets
        staff = native_staff_targets(request)  # nullable-owner lookups, native only (MOB-STAFF)
        if staff is not None:
            targets, native_route_allowed = targets | staff[0], True
            invalid = invalid or staff[1] or len(targets) > 1
    from .origin_scope_routes_public_pages import GLOBAL_ROUTES
    if url_name in GLOBAL_ROUTES:
        raise PermissionDenied(gettext("Global organization pages cannot select a makerspace."))
    from .origin_scope_concealment import is_object_addressed, uniform_object_refusal
    if (staff_grant and native_route_allowed and is_object_addressed(request)
            and (invalid or (targets and targets != {makerspace_id}))):
        raise uniform_object_refusal()  # decision 625: foreign == missing for an object id in the path
    if invalid or not native_route_allowed:
        raise PermissionDenied(gettext('Makerspace target could not be resolved.'))
    if targets and targets != {makerspace_id}:
        resolver = getattr(request, 'resolver_match', None)
        if 'makerspace_slug' in ((resolver.kwargs if resolver else None) or {}):
            # Decision 1119(b): a public foreign slug answers the missing-slug text, so it tells nothing more.
            raise PermissionDenied(gettext('Makerspace target could not be resolved.'))
        raise PermissionDenied(
            gettext('Makerspace target does not match the selected makerspace.')
        )
    if url_name in QUERY_SCOPED_ROUTES and targets != {makerspace_id}:
        # These listings narrow by their query parameter, not by the native selection,
        # so a native request must name the selected makerspace explicitly.
        raise PermissionDenied(
            gettext('This listing requires its makerspace query parameter to match the selection.')
        )
    request.selected_makerspace_id = makerspace_id
    request.selected_makerspace_membership = membership
    request.selected_makerspace_own_charges = own_charges
    request.selected_makerspace_route = url_name
    return makerspace_id


def _active_attested_grant(user, grant):
    return bool(
        grant
        and grant.user_id == getattr(user, 'pk', None)
        and grant.status == grant.Status.ACTIVE
        and grant.revoked_at is None
        and grant.attested_at is not None
    )


def require_native_selected_makerspace(request, makerspace_id=None):
    selected = getattr(request, 'selected_makerspace_id', None)
    membership = getattr(request, 'selected_makerspace_membership', None)
    if (
        selected is None
        or membership is None
        or (makerspace_id is not None and selected != makerspace_id)
    ):
        raise PermissionDenied(
            gettext('A matching native makerspace selection is required.')
        )
    return membership


def staff_origin_scope_allows(request, view=None):
    from .origin_scope_routes_public_pages import (
        ORGANIZATION_PAGE_EDITORS, organization_editor_origin_allowed,
    )
    match = getattr(request, 'resolver_match', None)
    if getattr(match, 'url_name', '') in ORGANIZATION_PAGE_EDITORS:
        return organization_editor_origin_allowed(request)
    scope = staff_origin_scope(request)
    if scope is NO_STAFF_ORIGIN_SCOPE:
        return True
    if scope is AMBIGUOUS_STAFF_ORIGIN_SCOPE:
        return False
    resolution = request_route_targets(request, view)
    url_name, targets, invalid, route_recognized = resolution
    if url_name in TARGET_SET_LOOKUPS:
        return bool(
            route_recognized
            and not invalid
            and targets
            and targets.issubset({scope})
        )
    target = _target_makerspace_id(request, view, resolution=resolution)
    if target is None:
        return _global_endpoint_allowed(request)
    return target == scope


def object_in_staff_origin_scope(request, obj):
    scope = staff_origin_scope(request)
    if scope is NO_STAFF_ORIGIN_SCOPE:
        return True
    if scope is AMBIGUOUS_STAFF_ORIGIN_SCOPE:
        return False
    target = _object_makerspace_id(obj)
    return target is None or target == scope


def _global_endpoint_allowed(request):
    match = getattr(request, 'resolver_match', None)
    return getattr(match, 'url_name', '') == 'admin-makerspaces'


def _target_makerspace_id(request, view=None, *, resolution=None):
    if resolution is None:
        resolution = request_route_targets(request, view)
    _url_name, targets, invalid, route_recognized = resolution
    # Query/body makerspace ids are merely client hints. Unless the URL registry says
    # the route knows how to apply them, they must never turn an unknown object route
    # into an origin-scoped grant.
    if not route_recognized or invalid or len(targets) != 1:
        return None
    return next(iter(targets))


def _object_makerspace_id(obj):
    makerspace_id = getattr(obj, 'makerspace_id', None)
    if makerspace_id is not None:
        return makerspace_id
    bucket = getattr(obj, 'bucket', None)
    if bucket is not None:
        return getattr(bucket, 'makerspace_id', None)
    print_request = getattr(obj, 'print_request', None)
    if print_request is not None:
        return getattr(print_request, 'makerspace_id', None)
    return None
