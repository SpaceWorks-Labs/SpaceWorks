"""Consumable/procurement notification adapter with source and type authority."""
from apps.accounts import rbac
from apps.hardware_requests.notifications_p2 import content, fanout, revision
from apps.integrations.destinations import NotificationScope
from apps.integrations.email_templates import render
from apps.integrations.email_templates_registry_helpers import bag
from apps.integrations.notification_sources import NotificationSource, register_source
from apps.hardware_requests.notifications_p2 import safe_adapter
from .notifications_p2_certifications import staff_allowed

KIND = "machines.procurement"


def version(item):
    return revision(item.updated_at, item.status, item.machine_type_id)


def _machine(item):
    if item.resulting_machine_id:
        return item.resulting_machine
    if item.source_pool_id:
        return item.source_pool.machine
    if item.resulting_pool_id:
        return item.resulting_pool.machine
    return None


def eligible(envelope):
    from apps.procurement.models import ToBuyItem
    item = rbac.scope_notification_policy(ToBuyItem.objects.all(),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id).first()
    if item is None or version(item) != envelope.revision or envelope.audience != "staff":
        return False
    from apps.makerspaces.folded_capabilities import capability_on, tobuy_key
    if not capability_on(item.makerspace, tobuy_key(item.kind)):
        return False
    if envelope.recipient_id and (machine := _machine(item)) is not None:
        from apps.accounts.models import User
        from .access import can_manage_machine

        recipient = User.objects.filter(pk=envelope.recipient_id).first()
        if (recipient is None or machine.makerspace_id != envelope.makerspace_id
                or not can_manage_machine(recipient, machine)):
            return False
    elif item.machine_type_id and not staff_allowed(envelope, item.machine_type_id):
        return False
    return item.status == "received" if envelope.event == "procurement_received" else item.status in {"requested", "approved", "ordered"}


@safe_adapter
def notify(item, event):
    machine = _machine(item)
    context = {"makerspace": bag(name=item.makerspace.name), "event_name": event,
               "subject": bag(id=item.pk, name=item.name[:160])}
    return fanout(space=item.makerspace, feature="stock", stream="stock", event=event,
        kind=KIND, source=item.pk, version=version(item), subject=item,
        staff=content(render(item.makerspace, "stock", "staff", event, context)), staff_context=context,
        scope=NotificationScope(machine=machine, machine_type=item.machine_type_id),
        context={"to_buy_item_id": item.pk})


def register():
    register_source(KIND, NotificationSource(eligible))
