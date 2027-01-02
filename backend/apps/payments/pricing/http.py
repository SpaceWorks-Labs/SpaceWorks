"""Shared lookups for the pricing endpoints: the space, the domain gate, the switches.

Every staff pricing route resolves its makerspace through rbac (a space the caller holds
none of the named actions in is 404 unless the caller has standing there, then exactly 403: 593(1)), refuses a domain whose module is off
(`pricing_domain_unknown`) and refuses everything while `charges.pricing` is off
(`pricing_disabled`) -- a switched-off feature leaves no API surface (#95).
"""

from django.http import Http404

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.servability import servable_queryset
from apps.payments.pricing.components import DOMAIN_MODULES, SETTINGS_MODULES, domain_known
from apps.payments.pricing.errors import PricingDisabled, PricingDomainUnknown
from apps.payments.pricing.rates import PRICING_FEATURE


def space_for(actor, makerspace_id, *actions, lock=False, before=None):
    """The space for ANY-of `actions`: 404 without standing, exactly 403 with standing but none of them (593(1)).

    `before(space)` runs on the 403 path only, so the surface's own switch (`charges.pricing`, the domain module)
    still answers its 404 ahead of the refusal (448, 673).
    """
    from apps.admin_api.permissions import deny_local

    scope = rbac.makerspaces_for_actions(actor, *actions)
    spaces = servable_queryset()
    allowed = spaces if scope is rbac.ALL else spaces.filter(pk__in=scope)
    if lock and allowed.filter(pk=makerspace_id).exists():  # otherwise the refusal below: 403 or 404, as for a read
        allowed = lock_makerspace_rows((makerspace_id,), role="write", rows=allowed)
    space = allowed.filter(pk=makerspace_id).first()
    if space is None:
        hidden = spaces.filter(pk=makerspace_id).first()
        if hidden is not None:
            deny_local(actor, hidden.pk, before=(lambda _pk: before(hidden)) if before else None)
        raise Http404
    return space


def require_pricing(makerspace):
    if not feature_enabled(makerspace, PRICING_FEATURE):
        raise PricingDisabled()


def require_domain(makerspace, domain):
    if not domain_known(domain) or not module_enabled(makerspace, DOMAIN_MODULES[domain]):
        raise PricingDomainUnknown(domain)


def domain_read_actions(domain):
    """Who may READ a domain's rate card: the SM, the domain's manager, or finance."""
    from apps.makerspaces.settings_authority_registry import MODULE_MANAGER_ACTIONS

    actions = [rbac.Action.MANAGE_MAKERSPACE, rbac.Action.VIEW_FINANCE]
    module = SETTINGS_MODULES.get(domain)
    if module in MODULE_MANAGER_ACTIONS:
        actions.append(MODULE_MANAGER_ACTIONS[module])
    if domain == "membership":
        actions.append(rbac.Action.MANAGE_MEMBERS)
    return actions


#: Any staff action that edits or reads a priced item; the per-item checks narrow further.
ITEM_ACTIONS = (rbac.Action.EDIT_INVENTORY, rbac.Action.MANAGE_MACHINES, rbac.Action.MANAGE_BOOKINGS,
                rbac.Action.VIEW_FINANCE, rbac.Action.MANAGE_MAKERSPACE)
