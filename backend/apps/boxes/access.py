from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError
from apps.accounts.bare_lookup import get_or_bare_404

from apps.accounts import rbac
from apps.admin_api.permissions import gate_local_action
from apps.boxes.models import QrCode
from apps.boxes.qr_lookup import normalize_scanned, pick_scanned
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.models import Makerspace


def makerspace_for_action(user, action, makerspace_id):
    return gate_local_action(
        user, action, Makerspace.objects.all(), field="id", pk=makerspace_id, before=_qr_module_first,
    )


def inventory_qr_codes(queryset=None):
    """Every QR an INVENTORY surface may touch: all of them except member cards.

    A member-card QR is an identity credential under `manage_member_cards`, resolved
    only by `member_card_services.resolve`. Every generic QR path -- scan, print,
    revoke, rebind, stocktake, self-checkout, direct handout -- filters through here,
    so an inventory role can neither read a person from a card nor revoke, rebind or
    check out against one (a member-card `target_id` is a MemberCard pk, which other
    paths would otherwise read as a Box or product pk).
    """
    queryset = QrCode.objects.all() if queryset is None else queryset
    return queryset.exclude(target_type=QrCode.TargetType.MEMBER_CARD)


def _qr_module_first(space_id):
    from apps.makerspaces.guards import require_module
    require_module(space_id, "qr_management")  # 448/622: the module-off 404 answers ahead of the 403


def _refuse_staff_without_action(user, action, queryset, filters):
    """Scoped miss on a QR that exists: staff without ``action`` get 403 after the module gate (593(1), 744)."""
    from apps.admin_api.permissions import deny_local
    hidden = queryset.filter(**filters).first()
    if hidden is not None and not rbac.can(user, action, hidden.makerspace_id):
        deny_local(user, hidden.makerspace_id, before=_qr_module_first)


def qr_for_action(user, action, **filters):
    queryset = rbac.scope_by_action(user, action, inventory_qr_codes())
    if not queryset.filter(**filters).exists():
        _refuse_staff_without_action(user, action, inventory_qr_codes(), filters)
    return get_or_bare_404(queryset, **filters)


def refuse_revoked_label(user, action, scan, module):
    """Tell staff who may use this scanner that the label was revoked; anyone else gets the plain 404 later."""
    revoked = rbac.scope_by_action(user, action, inventory_qr_codes()).filter(status=QrCode.Status.REVOKED)
    if scan.get("makerspace_id") is None:
        qr = revoked.filter(payload=normalize_scanned(scan["payload"])).first()
    else:
        qr = pick_scanned(revoked.filter(makerspace_id=scan["makerspace_id"]), scan["payload"])
    if qr is not None:
        from apps.makerspaces.guards import require_module
        require_module(qr.makerspace_id, module)
        raise NotFound(revoked_label_text(), code="qr_revoked")


def revoked_label_text():
    return gettext("This label was revoked and no longer works. Scan the new label, or print one under QR labels.")


def scanned_qr_for_action(user, action, value, *, makerspace_id=None):
    """The ACTIVE inventory QR a scanned string names, or 404.

    External label values are unique only per makerspace, so they resolve ONLY when the
    caller pins `makerspace_id`; unpinned, this is the old payload-only lookup. Pinning
    also bounds the payload match, which keeps origin-scope (`qr-resolve`/`qr-scan`
    target the pinned space) and the view in agreement.
    """
    queryset = rbac.scope_by_action(user, action, inventory_qr_codes()).filter(status=QrCode.Status.ACTIVE)
    everywhere = inventory_qr_codes().filter(status=QrCode.Status.ACTIVE)  # 593(1), 744: staff without the action get 403
    if makerspace_id is None:
        filters = {"payload": normalize_scanned(value)}
        if not queryset.filter(**filters).exists():
            _refuse_staff_without_action(user, action, everywhere, filters)
        return get_or_bare_404(queryset, **filters)
    qr = pick_scanned(queryset.filter(makerspace_id=makerspace_id), value)
    if qr is None:
        hidden = pick_scanned(everywhere.filter(makerspace_id=makerspace_id), value)
        if hidden is not None and not rbac.can(user, action, hidden.makerspace_id):
            from apps.admin_api.permissions import deny_local
            deny_local(user, hidden.makerspace_id, before=_qr_module_first)
        raise Http404
    return qr


def locked_qr_for_action(user, action, **filters):
    queryset = rbac.scope_by_action(
        user, action, inventory_qr_codes(QrCode.objects.select_for_update())
    )
    if not rbac.scope_by_action(user, action, inventory_qr_codes()).filter(**filters).exists():
        _refuse_staff_without_action(user, action, inventory_qr_codes(), filters)
    return get_or_bare_404(queryset, **filters)


def rebind_targets(user, target_type):
    model = InventoryProduct if target_type == QrCode.TargetType.PRODUCT else InventoryAsset
    return rbac.scope_by_action(user, rbac.Action.EDIT_INVENTORY, model.objects.all())


def require_labelable_asset(asset):
    if asset.status == InventoryAsset.Status.RETIRED:
        raise ValidationError({"detail": gettext("Retired units cannot be labelled.")}, code="asset_retired")
