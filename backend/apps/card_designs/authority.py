"""Who may see and edit a card design (SPEC §11, #128, Q-I9). All scoping goes through rbac.

* member cards: `MANAGE_MEMBER_CARDS` in the space (`membership` on).
* ID programmes: `MANAGE_ID_PROGRAMMES` on the host space, including through the
  organisation branch (`membership.id_programmes` on).
* event cards and tickets: EVERY organiser of that event, i.e. anyone holding the
  event's edit permission -- host event staff, co-hosting organisations' members acting
  through `EventOrganizer`, a member assigned as organiser -- and nobody with only a
  check-in, judging, mentoring or volunteer grant (Q-I9). An organisation library
  default and the space-wide event default need `MANAGE_EVENTS`.
"""
from django.utils.translation import gettext
from django.http import Http404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac

from .models import CardDesign
from .switches import domain_on

EVENT_DOMAINS = (CardDesign.Domain.EVENT_CARD, CardDesign.Domain.EVENT_TICKET)


def can_edit(actor, design):
    domain = design.domain
    if domain == CardDesign.Domain.MEMBER_CARDS and design.organization_id:
        # O-B4: an organisation default reaches every owned space, so it needs the action in all of them.
        from .org_default import can_manage
        return can_manage(actor, design.organization_id)
    if domain == CardDesign.Domain.MEMBER_CARDS:
        return rbac.can(actor, rbac.Action.MANAGE_MEMBER_CARDS, design.makerspace_id)
    if domain == CardDesign.Domain.STAFF_CARDS:  # O-B4 part 2: the staff design needs card management
        from .staff_card_services import can_manage
        return can_manage(actor, design.makerspace_id)
    if domain == CardDesign.Domain.ID_PROGRAMME:
        return rbac.can(actor, rbac.Action.MANAGE_ID_PROGRAMMES, design.makerspace_id)
    if design.event_id:
        from apps.events import event_authority
        from apps.events.event_permissions import EDIT_DETAILS
        return event_authority.can(actor, design.event, EDIT_DETAILS)
    return rbac.can(actor, rbac.Action.MANAGE_EVENTS, design.makerspace_id)


def acted_for(actor, design):
    """The organisation an event organiser acted for, when not as host-space staff."""
    if design.domain not in EVENT_DOMAINS or not design.event_id:
        return None
    if rbac.can(actor, rbac.Action.MANAGE_EVENTS, design.makerspace_id):
        return None
    from apps.organizations.models import OrganizationMembership
    row = OrganizationMembership.objects.filter(user=actor, status="active",
                                                organization__organized_events__event_id=design.event_id).first()
    return row.organization_id if row else None


def require_edit(actor, design):
    if not domain_on(design.makerspace, design.domain):
        raise NotFound()
    if not can_edit(actor, design):
        raise PermissionDenied(gettext("You cannot edit this card design."))
    return design


def design_for(actor, pk):
    design = CardDesign.objects.select_related("makerspace", "event", "programme").filter(pk=pk).first()
    if design is None:
        # Bare Http404, exactly what `deny_local` raises for a foreign design: `get_object_or_404` would add
        # "No CardDesign matches the given query." and so tell a missing id from another space's id.
        raise Http404
    from .approval import can_approve
    if not (can_edit(actor, design) or can_approve(actor, design)):
        # 593(1): standing in the design's space without either action is 403 (after the domain switch, 673);
        # a design in a space the actor has no standing in does not exist for them (404).
        from apps.admin_api.permissions import deny_local
        deny_local(actor, _standing_space(actor, design), before=lambda _space_id: _require_domain_on(design))
    _require_domain_on(design)
    return design


def _standing_space(actor, design):
    """The space a refusal is judged in. An organisation default is judged in the spaces owned now, not in the
    one its row was made in, which may have left."""
    if design.domain != CardDesign.Domain.MEMBER_CARDS or not design.organization_id:
        return design.makerspace_id
    from apps.accounts.tenant_refusal import has_staff_standing

    from .org_default import in_use_space_ids
    for space_id in in_use_space_ids(design.organization_id):
        if has_staff_standing(actor, space_id):
            return space_id
    raise Http404


def _require_domain_on(design):
    if not domain_on(design.makerspace, design.domain):
        raise NotFound()


def space_for(actor, makerspace_id, action=rbac.Action.MANAGE_MEMBER_CARDS, *, module="membership"):
    from apps.admin_api.permissions import gate_local_action
    from apps.makerspaces.guards import require_module
    from apps.makerspaces.models import Makerspace

    def module_guard(space_id):  # 673: the module's 404 answers ahead of the 403
        if module:
            require_module(space_id, module)

    # 593(1): standing without the action is 403, no standing (or no space) is 404.
    space = gate_local_action(actor, action, Makerspace.objects.all(), field="id", before=module_guard,
                              pk=makerspace_id)
    module_guard(space)
    return space
