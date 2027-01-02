"""Direct machine-operator authority is separate from a person's staff role set."""
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource
from .access import can_hold_operator
from .models import MachineOperator

SOURCE = "machines.operator_authority"
RANK = {None: 0, "operate": 1, "manage": 2, "full": 3}


def changed(machine, actor, user, before, after):
    if before == after:
        return
    receipt = audit.record(actor, "machine.authority_notice_queued", makerspace=machine.makerspace,
        target=user, meta={"machine_id": machine.pk, "level": after})
    if before in {"manage", "full"} and RANK[after] < RANK[before]:
        from apps.accounts.authority_notices import record
        record(actor, user, "staff_role_changed", makerspace=machine.makerspace, subject=machine)
    elif RANK[after] > RANK[before]:
        emit(makerspace=machine.makerspace, recipient=user, feature="api_access", stream="accounts",
            event="staff_role_granted", audience="member", source_kind=SOURCE,
            source_id=str(receipt.pk), revision=str(receipt.event_uuid),
            dedup_key=f"machine-authority:{receipt.pk}:{user.pk}")


def eligible(envelope):
    from apps.makerspaces.platform import module_enabled
    receipt = AuditLog.objects.filter(pk=envelope.source_id, action="machine.authority_notice_queued",
        makerspace_id=envelope.makerspace_id, target_type="accounts.user", target_id=str(envelope.recipient_id)).first()
    if not receipt or str(receipt.event_uuid) != envelope.revision or envelope.event != "staff_role_granted":
        return False
    latest = AuditLog.objects.filter(action="machine.authority_notice_queued", makerspace_id=envelope.makerspace_id,
        target_type="accounts.user", target_id=str(envelope.recipient_id),
        meta__machine_id=receipt.meta["machine_id"]).order_by("-pk").first()
    if not latest or latest.pk != receipt.pk or not module_enabled(envelope.makerspace, "machines"):
        return False
    operator = MachineOperator.objects.select_related("user").filter(
        machine_id=receipt.meta["machine_id"], machine__makerspace_id=envelope.makerspace_id, machine__is_active=True,
        user_id=envelope.recipient_id, access_level=receipt.meta["level"]).first()
    return operator is not None and can_hold_operator(operator.user, envelope.makerspace_id)


def register():
    from apps.integrations.notification_sources import register_source
    from apps.integrations.notification_catalog_authority import render
    register_source(SOURCE, NotificationSource(eligible, render))
