"""Who may use space templates: anyone who may manage member cards, ID programmes or events in the space.

A space the actor has no standing in (or that does not exist) is 404 (`NotFound`); local staff holding none of the three actions
get 403 (593(1), `deny_local`); a design-bound step (save from a design,
apply to a design) additionally needs `authority.can_edit` on that design.
"""
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac

ACTIONS = (rbac.Action.MANAGE_MEMBER_CARDS, rbac.Action.MANAGE_ID_PROGRAMMES, rbac.Action.MANAGE_EVENTS)


def space_for(actor, makerspace_id):
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.filter(pk=makerspace_id).first()
    if space is None:
        raise NotFound()
    if not any(rbac.can(actor, action, space.pk) for action in ACTIONS):
        from django.http import Http404

        from apps.admin_api.permissions import deny_local
        try:
            deny_local(actor, space.pk)
        except Http404:  # 593(1): no standing in the space reads as "not found" (the DRF class, so service callers see one type)
            raise NotFound() from None
    return space


def space_for_read(actor, makerspace_id):
    """`space_for`, widened for READING the brand kit (decision 965): anyone who may edit a card design in the space also
    reads its kit, including an event organiser acting through `EventOrganizer` on their event's design. The check is the
    existing design-edit authority (`authority.can_edit`), not a new rule. Writing still goes through `space_for`."""
    try:
        return space_for(actor, makerspace_id)
    except (NotFound, PermissionDenied):
        from apps.events import event_authority
        from apps.events.event_permissions import EDIT_DETAILS
        from apps.events.models import Event
        from apps.makerspaces.models import Makerspace

        from .authority import EVENT_DOMAINS
        from .models import CardDesign
        from .switches import domain_on

        space = Makerspace.objects.filter(pk=makerspace_id).first()
        if space is None:
            raise
        domains = [domain for domain in EVENT_DOMAINS if domain_on(space, domain)]
        if domains:
            events = event_authority.events_for(actor, EDIT_DETAILS, Event.objects.filter(makerspace=space))
            if CardDesign.objects.filter(makerspace=space, domain__in=domains, event_id__in=events.values("pk")).exists():
                return space
        raise


def row_for(actor, pk):
    from .models import CardTemplate
    row = CardTemplate.objects.select_related("makerspace").filter(pk=pk).first()
    if row is None:
        raise NotFound()  # same bare answer `space_for` gives a template of another space (no "No CardTemplate matches")
    return space_for(actor, row.makerspace_id), row


def design_in_space(actor, space, design_id):
    from .authority import can_edit
    from .models import CardDesign
    design = get_object_or_404(CardDesign, pk=design_id, makerspace=space)
    if not can_edit(actor, design):
        raise PermissionDenied(gettext("You cannot edit this card design."))
    return design
