"""The one seam every price save calls after it has written the new price (#163A).

`on_price_change(actor, makerspace, area, target=..., find=...)` runs inside the save's
own transaction, so the finder re-prices items under the price just written:

* during a preview (`?price_drop_preview=1`) the affected items are collected and the
  save is rolled back by the view (`preview.py`); with the switch off that is a 404;
* on a real save with `charges.price_drop_refunds` on, each affected item gets its
  refund case through `add_due_share` -- an open case on the same charge grows instead
  (one active case per charge, R1) -- and ONE `pricing.price_drop_refunds_opened` audit
  row names the cases. Each case also writes its own `payment.refund_case_opened`;
* with the switch off a save opens nothing (the finder is not even run).

* staff limited to one unit may not make such a save: its refunds, and the preview's
  payment rows, would cover people of every unit (decision 2237). A price change that
  refunds nobody stays open to them.

No money moves here: every case waits for the Space Manager or a finance admin.
"""

from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.member_unit_scope import holds_space_wide, is_narrowed
from apps.makerspaces.platform import feature_enabled
from apps.payments.models import RefundCase
from apps.payments.price_drop import FEATURE, open_items
from apps.payments.price_drop.preview import PreviewUnavailable, active_collector, note_not_covered

AREA_ACTIONS = {"bookings": rbac.Action.MANAGE_BOOKINGS, "machines": rbac.Action.MANAGE_MACHINES,
                "events": rbac.Action.MANAGE_EVENTS, "membership": rbac.Action.MANAGE_MAKERSPACE}


def require_refunds_for_everyone(actor, makerspace, area):
    """403 `unit_scope_forbids` when a unit-limited actor's price save would refund people of any unit."""
    actions = (AREA_ACTIONS[area], rbac.Action.MANAGE_MAKERSPACE)
    if not is_narrowed(actor, makerspace.pk, actions[0]) or holds_space_wide(actor, makerspace.pk, actions):
        return
    error = PermissionDenied()
    error.detail = {"code": "unit_scope_forbids", "detail": gettext(
        "People who already paid would get money back. Your role is limited to one unit, so ask staff of the "
        "whole space to lower this price.")}
    raise error


def open_share(affected, *, actor, reason_code, source):
    from apps.payments.services_refund_partial import add_due_share
    return add_due_share(affected.payment, amount=affected.difference, reason_code=reason_code, actor=actor,
                         snapshot={"source": source, "item": affected.item, "area": affected.area,
                                   "before": str(affected.before), "after": str(affected.after), **affected.facts})


def on_price_change(actor, makerspace, area, *, target, find):
    """Collect (preview) or open (save) the price-drop cases one price save causes."""
    collector = active_collector()
    enabled = feature_enabled(makerspace, FEATURE)
    if collector is not None:
        if not enabled:
            raise PreviewUnavailable()
        items = list(find())
        if items:
            require_refunds_for_everyone(actor, makerspace, area)
        for affected in items:
            if affected.uncovered:
                note_not_covered(affected.payment, affected.item_type, affected.item_id, affected.label,
                                 affected.difference)
            else:
                collector.items.append(affected)
        return []
    if not enabled:
        return []
    items = list(find())
    if not items:
        return []
    require_refunds_for_everyone(actor, makerspace, area)
    cases = []
    for affected in items:
        if affected.uncovered:
            open_items.record(actor, makerspace, affected.item_id, affected.payment, affected.difference)
            continue
        case = open_share(affected, actor=actor, reason_code=RefundCase.ReasonCode.PRICE_DROP, source="price_drop")
        if case is not None:
            cases.append(case)
    audit.record(actor, "pricing.price_drop_refunds_opened", makerspace=makerspace, target=target, meta={
        "area": area, "items": len(items), "case_ids": sorted({case.pk for case in cases}),
        "payment_ids": sorted({affected.payment.pk for affected in items}),
    })
    return cases
