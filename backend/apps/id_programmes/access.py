"""Authority for ID programmes (SPEC §11): actions on the HOST space, through rbac only.

`MANAGE_ID_PROGRAMMES` (implies `VIEW_ID_PROGRAMMES`) is held by the Space Manager and is
available through the organisation branch, so organisation governors can run
programmes without a space role. No new scoping axis: every programme
query is `rbac.scope_by_action` on the host makerspace. The capability
`membership.id_programmes` must be on, or every route is 404.
A programme's holders belong to no member unit, so a role limited to one unit is refused
(403 `unit_scope_forbids`, decision 2242).
"""
from django.utils.translation import gettext
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.card_designs.switches import programmes_on
from apps.makerspaces.member_unit_scope import is_narrowed, require_space_wide

from .models import IdProgramme, IdProgrammeCard

VIEW, MANAGE = rbac.Action.VIEW_ID_PROGRAMMES, rbac.Action.MANAGE_ID_PROGRAMMES


def programmes_for(actor, action=VIEW):
    return rbac.scope_by_action(actor, action, IdProgramme.objects.select_related("organization", "makerspace"))


def _programmes_guard(makerspace_id):
    """The surface's capability guard: it answers 404 ahead of a 403 (593, 448)."""
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=makerspace_id).first()
    if space is None or not programmes_on(space):
        raise Http404


def _visible(actor, pk, model, relations, refusal, action):
    """One row by id: no standing or no row is 404; standing without VIEW is 403 (593(1)), after the capability guard."""
    from apps.admin_api.permissions import gate_local_action
    row = gate_local_action(actor, VIEW, model.objects.select_related(*relations), before=_programmes_guard, pk=pk)
    if not programmes_on(row.makerspace):
        raise Http404
    if action == MANAGE and not rbac.can(actor, MANAGE, row.makerspace_id):
        raise PermissionDenied(refusal)
    require_space_wide(actor, row.makerspace_id, action)
    return row


def programme_for(actor, pk, action=VIEW):
    return _visible(actor, pk, IdProgramme, ("organization", "makerspace"),
                    gettext("You can view this programme but not change it."), action)


def card_for(actor, pk, action=VIEW):
    return _visible(actor, pk, IdProgrammeCard, ("programme__organization", "makerspace"),
                    gettext("You can view this card but not change it."), action)


def can_manage(actor, programme):
    return rbac.can(actor, MANAGE, programme.makerspace_id) and not is_narrowed(actor, programme.makerspace_id, MANAGE)


def whole_space_rows(actor, rows):
    """The programmes of spaces the actor sees whole. When the unit limit hides every one, say so, not "none"."""
    shown = [row for row in rows if not is_narrowed(actor, row.makerspace_id, VIEW)]
    if rows and not shown:
        require_space_wide(actor, rows[0].makerspace_id, VIEW)
    return shown
