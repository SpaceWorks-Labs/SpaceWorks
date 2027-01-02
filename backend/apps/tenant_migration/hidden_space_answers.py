"""An object of an archived or moved-out space refuses a stranger as a missing object does (decision 2447).

Paused spaces are refused before their view (locked_request). Archived and moved ones run the view, whose own
checks (input, then authority) would otherwise tell a caller with no tie to the space that the object exists.
Only a refusal is replaced, so nothing the view did or served changes, and a caller with a tie (hidden_space_caller)
keeps the real reason.
"""
from django.db.models import Q

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateUnavailable
from apps.tenant_migration.hidden_space_caller import OBJECT_RESOLVERS, SPACE_CAPTURES, has_tie
from apps.tenant_migration.http_tenant_registry import SAFE_METHODS
from apps.tenant_migration.http_tenant_resolution import declaration_for, resolve_tenant_targets
from apps.tenant_migration.locked_request import locked_api_response
from apps.tenant_migration.locked_targets import missing_target

#: 404 too: the account's route gate answers "not found" for a hidden space before a missing id reaches its own.
REFUSALS = frozenset({400, 403, 404, 409})


def conceal_hidden_refusal(request, response):
    view = (getattr(response, "renderer_context", None) or {}).get("view")
    match = getattr(request, "resolver_match", None)
    if view is None or match is None or response.status_code not in REFUSALS:
        return response
    if SPACE_CAPTURES & set(match.captured_kwargs or {}):
        return response
    declaration = declaration_for(match, request.method)
    if declaration is None or declaration.resolver not in OBJECT_RESOLVERS:
        return response
    try:
        targets = resolve_tenant_targets(request, match, declaration)
    except SourceMigrationGateUnavailable:
        return response
    if not targets or not Makerspace.objects.filter(
        Q(archived_at__isnull=False) | Q(lifecycle_state="migrated_out"), pk__in=targets,
    ).exists():
        return response
    if has_tie(view.request, match, declaration, targets):
        return response
    return _missing_objects_answer(request, match, view.request)


def _missing_objects_answer(request, match, parsed):
    """Ask again about an object that does not exist, the way such an address is answered."""
    missing, _data = missing_target(request, match, None)
    request.resolver_match = missing
    try:
        if request.method not in SAFE_METHODS:  # a missing write address is refused before dispatch
            return locked_api_response(request, missing, (), None, {}, original=parsed).render()
        answer = match.func(request, *missing.args, **missing.kwargs)
        return answer.render() if hasattr(answer, "render") else answer
    finally:
        request.resolver_match = match
