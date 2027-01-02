"""Hand a damaged return line off to repairs, and read a loan's repair context back.

A return that records damage writes an immutable `RequesterAccountability` line with its
return photo (`return_helpers`). With `inventory.repairs` on, the area manager (Inventory
Manager or Space Manager) opens one repair issue for that line:

* source `loan`, linked to the loan and to the line itself (`IssueReport.return_line`,
  unique), subject the damaged unit when exactly one is known, else the item;
* it starts triaged with L12's work order, exactly like a staff-opened job;
* the return photo is referenced by id through the line, never copied into `IssuePhoto`;
* replaying the handoff answers the issue already opened (idempotent per line);
* it alerts staff like a reported issue and, when the repair is fixed or rejected, tells the
  borrower (`notify.loan_borrower_repair`); item managers and `accept_request` reviewers may hand off.

The return itself never waits on this: with repairs off there is simply no handoff, and
charges stay with `loan_charges_damage` (nothing here raises or reads money owed).
"""

import re

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.maintenance import work_orders
from apps.makerspaces.folded_capabilities import require_capability_locked

from . import areas, errors, history, notify

AREA = areas.INVENTORY
OPENING_DESCRIPTION_LIMIT = 4000


def is_manager(actor, space):
    return areas.manager_may(actor, space.pk, "inventory_product")


def require_manager(actor, space):
    """The item manager, or (dec 221c) a request reviewer who saw the damaged return."""
    areas.require(space, areas.REPAIRS[AREA])
    if not (is_manager(actor, space) or rbac.can(actor, rbac.Action.ACCEPT_REQUEST, space.pk)):
        raise errors.out_of_scope()


def loans(actor, space):
    """Reviewers may see only the loans whose source they can act on."""
    if is_manager(actor, space):
        from apps.hardware_requests.models import HardwareRequest
        return HardwareRequest.objects.filter(makerspace=space)
    from apps.hardware_requests.loan_context_access import authorized_request_queryset
    return authorized_request_queryset(actor, space)


def damaged_lines(space, request_id):
    from apps.hardware_requests.models import RequesterAccountability
    return (RequesterAccountability.objects
            .filter(makerspace=space, request_id=request_id,
                    issue_type=RequesterAccountability.IssueType.DAMAGED)
            .select_related("request_item__product").order_by("pk"))


def return_remark(line):
    """The return's own remark (one `ReturnEvent` per return photo), else the line's note."""
    from apps.hardware_requests.models import ReturnEvent
    if line.evidence_photo_id:
        event = ReturnEvent.objects.filter(evidence_id=line.evidence_photo_id, request_id=line.request_id,
                                           makerspace_id=line.makerspace_id).only("remark").first()
        if event is not None and event.remark:
            return event.remark
    return line.description or ""


def damaged_asset(line):
    """The one damaged unit this line names, when the return identified exactly one."""
    from apps.hardware_requests.models import HardwareRequestItemAsset
    if line.quantity != 1 or not line.request_item_id or not line.evidence_photo_id:
        return None
    links = list(HardwareRequestItemAsset.objects.filter(
        request_item_id=line.request_item_id, outcome=HardwareRequestItemAsset.Outcome.DAMAGED,
        return_event__evidence_id=line.evidence_photo_id).select_related("asset")[:2])
    return links[0].asset if len(links) == 1 else None


def _subject(line):
    asset = damaged_asset(line)
    if asset is not None and asset.makerspace_id == line.makerspace_id:
        return "inventory_asset", asset, {"asset": asset, "product": asset.product}
    product = line.request_item.product if line.request_item_id else None
    if product is None:
        raise errors.bad_state("This return line names no item to repair.", "return_line_no_item")
    return "inventory_product", product, {"product": product}


def _handoff_audit_meta(issue):
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(makerspace_id=issue.makerspace_id, action="repair.loan_handoff",
        target_type=issue._meta.label_lower, target_id=str(issue.pk)).order_by("pk").values_list(
            "meta", flat=True).first() or {}


def _opening_suffix(remark, note):
    return "\n".join(part for part in (").", f"Return remark: {remark}" if remark else "", note) if part)


def _opening_product_name(description, quantity, suffix):
    _, marker, tail = description.partition(f" ({quantity} x ")
    if not marker:
        return ""
    # The delimiter can occur inside a product name, so match it against
    # the original remark and note, including when the description was truncated.
    for match in re.finditer(r"\)\.(?=\n|$)", tail):
        offset = len(description) - len(tail) + match.start()
        if description[offset:] == suffix[:OPENING_DESCRIPTION_LIMIT - offset]:
            return tail[:match.start()]
    # Older records can lack the remark or note used to build the description.
    summary = tail.partition("\n")[0]
    return summary[:-2] if summary.endswith(").") else ""


def _opening_receipt(issue, line, audit_meta, *, suffix):
    # Blank labels mean the opening record did not retain a usable value. Tags
    # are never read from the current asset, including on the first acknowledgement.
    receipt = dict(product_name="", asset_tag="", subject_label="",
                   work_order_initial_updated_at=audit_meta.get("work_order_initial_updated_at"))
    receipt["product_name"] = _opening_product_name(issue.description, line.quantity, suffix)
    if issue.subject_type == "inventory_product":
        receipt["subject_label"] = receipt["product_name"]
    if issue.subject_type == "inventory_asset":
        # Some older audit rows retained asset labels. A fingerprint cannot recover one.
        for field in ("asset_tag", "subject_label"):
            label = audit_meta.get(field)
            if isinstance(label, str) and not label.startswith("hmac-sha256:"):
                receipt[field] = label
    return receipt


def hand_off(actor, space, request_id, accountability_id, *, note=""):
    """Open or replay the repair for an authorized damaged return line."""
    from apps.maintenance.models import IssueEvent, IssueReport
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    require_manager(actor, space)
    note = str(note or "").strip()
    with transaction.atomic():
        assert_write_allowed(space.pk)
        space = require_capability_locked(space, areas.REPAIRS[AREA])
        require_manager(actor, space)
        get_object_or_404(loans(actor, space), pk=request_id)
        line = get_object_or_404(damaged_lines(space, request_id).select_for_update(of=("self",)), pk=accountability_id)
        detail = is_manager(actor, space)
        existing = IssueReport.objects.filter(makerspace=space, return_line=line).first()
        if existing is not None:
            original = existing.events.filter(kind=IssueEvent.Kind.TRIAGED).only("actor_id", "note").first()
            may_compare = detail or (original is not None and original.actor_id == actor.pk)
            if may_compare and (original is None or original.note.strip() != note):
                raise errors.bad_state(gettext("This operation was already used for different input."),
                                       "operation_conflict")
            suffix = _opening_suffix(return_remark(line), original.note if original else "")
            receipt = _opening_receipt(existing, line, _handoff_audit_meta(existing), suffix=suffix)
            return line, existing, False, receipt, detail
        subject_type, subject, fields = _subject(line)
        product = fields["product"]
        suffix = _opening_suffix(return_remark(line), note)
        description = f"Returned damaged on loan #{line.request_id} ({line.quantity} x {product.name}{suffix}"
        issue = IssueReport.objects.create(
            makerspace=space, area=AREA, subject_type=subject_type, source=IssueReport.Source.LOAN,
            loan_id=line.request_id, return_line=line, title=f"Damaged on return: {product.name}"[:200],
            description=description[:OPENING_DESCRIPTION_LIMIT], state=IssueReport.State.TRIAGED, **fields)
        issue.work_order = work_orders.create_work_order(
            actor, space, subject_type=subject_type, subject=subject, title=issue.title,
            description=issue.description, authorized=True)  # require_manager already admitted the actor
        issue.save(update_fields=["work_order", "updated_at"])
        opening_meta = {
            "request_id": line.request_id, "accountability_id": line.pk, "evidence_id": line.evidence_photo_id,
            "work_order_id": issue.work_order_id, "subject_type": subject_type, "by_reviewer": not detail,
            "work_order_initial_updated_at": issue.work_order.updated_at.isoformat()}
        history.step(issue, "triaged", actor, "repair.loan_handoff", note=note, meta=opening_meta)
        receipt = _opening_receipt(issue, line, opening_meta, suffix=suffix)
        # Same staff notice and issue_reported webhook as a member's report (dec 221c); only on
        # first creation, so an idempotent replay never alerts twice. Fail-safe by `safe_adapter`.
        notify.staff(issue, "issue_reported")
    return line, issue, True, receipt, detail
