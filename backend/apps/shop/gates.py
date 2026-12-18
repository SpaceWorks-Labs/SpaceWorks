"""The shop's switches and staff scoping, checked at every boundary (#95, LANE-RULES §9).

With the `shop` module off every shop route answers 404 `module_disabled`, and with a feature
off its routes answer 404 `feature_disabled`; data is kept. Staff spaces resolve through rbac
(`scope_by_action`), concealing foreign spaces. Local staff and community members
lacking the action receive the missing-action 403 (481/494/593).
"""

from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.guards import SurfaceOff, feature_off, module_off

from .errors import ShopRefused

MANAGE, SELL, VIEW = rbac.Action.MANAGE_SHOP, rbac.Action.SELL_SHOP, rbac.Action.VIEW_SHOP


def is_on(space, key=None):
    return module_enabled(space, "shop") and (key is None or feature_enabled(space, key))


def require_shop(space):
    if not module_enabled(space, "shop"):
        raise module_off("shop", gettext("This space does not run a shop."))
    return space


def require_feature(space, key):
    require_shop(space)
    if not feature_enabled(space, key):
        raise feature_off(key, gettext("This shop feature is switched off."))
    return space


def stock_source_enabled(space, variant, *, bundles=False):
    """New baskets respect the link switch without changing retained stock ownership."""
    if feature_enabled(space, "shop.consumable_link"):
        return True
    from apps.inventory.availability import shop_stock_units

    return not any(source.linked_product_id for source, _quantity in shop_stock_units(variant, 1, bundles=bundles))


def public_space(slug):
    """The space behind a public shop URL, when its online shop is open."""
    from apps.makerspaces.editions import require_public_surface
    from apps.makerspaces.lookup import get_public_makerspace

    space = get_public_makerspace(slug)
    require_public_surface("shop")
    if not getattr(space, "public_site_enabled", True):
        raise ShopRefused("shop_closed", gettext("This space does not run a shop."))
    return require_feature(space, "shop.online")


def staff_space(actor, makerspace_id, action=VIEW, *, conceal=True):
    """Resolve shop authority; staff without the action get 403, members with no staff standing 404 when `conceal` (593, 733)."""
    from apps.makerspaces.models import Makerspace

    # Local standing permits switch disclosure, never the requested action.
    local = rbac.scope_by_makerspace(
        actor, Makerspace.objects.all(), makerspace_field="pk").filter(pk=makerspace_id).first()
    if local is not None:
        require_shop(local)
        if not rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="pk").filter(
                pk=makerspace_id).exists():
            from apps.admin_api.permissions import deny_local; conceal and deny_local(actor, local.pk)  # staff: 403; none: 404 (733)
            raise PermissionDenied()
        return local
    # Preserve action-derived standing (for example a platform actor), and conceal outsiders.
    space = rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="pk").filter(pk=makerspace_id).first()
    if space is None:
        raise NotFound(gettext("Makerspace not found."))
    return require_shop(space)


def object_space(actor, space_id, action, model):
    """`staff_space` for a route addressed by an OBJECT id: an outsider gets the byte-identical answer an id that does not
    exist gets (flow audit FLOW-MONEY: the "Makerspace not found." wording used to tell the two apart across tenants)."""
    from django.http import Http404

    try:
        return staff_space(actor, space_id, action)  # members 404, staff without the action 403 (733/1204/1238)
    except SurfaceOff:
        from apps.accounts.tenant_refusal import has_staff_standing
        if has_staff_standing(actor, space_id):
            raise  # 673: the module gate answers first for staff of this space
        # a member must not learn the object exists
        raise Http404(
            f"No {model} matches the given query."  # i18n-ignore: byte-identical to Django's untranslated get_object_or_404 detail (concealment)
        ) from None
    except NotFound:
        raise Http404(
            f"No {model} matches the given query."  # i18n-ignore: byte-identical to Django's untranslated get_object_or_404 detail (concealment)
        ) from None


def write_allowed(space):
    """Refuse writes while this space is frozen for a move (the tenant-migration source gate)."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    assert_write_allowed(getattr(space, "pk", space))
    return space


def require_selling(space):
    """Decision 509: charges off keeps the catalogue, but refuses new sales."""
    from apps.payments.availability import charge_tracking_enabled

    require_shop(space)
    if not charge_tracking_enabled(space, "shop"):
        raise ShopRefused("charges_off", gettext("This shop is not taking orders right now."))
    return space


def online_rail(space):
    from apps.payments.availability import online_payments_enabled

    return online_payments_enabled(space, "shop")
