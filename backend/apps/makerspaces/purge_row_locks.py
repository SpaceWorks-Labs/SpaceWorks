"""Rows a purge deletes after their own children, locked first so the purge keeps the lock order."""

from django.apps import apps
from django.db.models import SET_NULL, Q

from apps.core.lock_order import lock_domain_parent

#: The mail records a module purge deletes, by their `source_kind`.
PURGED_MAIL = {
    "bookings": ("booking_broadcast", "bookings.booking", "bookings.owner_mailbox", "bookings.guest_mailbox"),
    "events": ("event_broadcast", "event_invitation"),
}


def lock_template_parents(makerspace):
    """Level 3: templates, message timing and card designs, before the acting account and the photos deleted first."""
    for app_label, model in (
        ("integrations", "EmailTemplate"), ("integrations", "MachineTypeEmailTemplate"), ("integrations", "ChatTemplate"),
        ("integrations", "NotificationTimingPolicy"), ("integrations", "ReminderRoutingSettings"),
        ("card_designs", "CardDesign"),
    ):
        _lock_parents(makerspace, app_label, model)


def _lock_parents(makerspace, app_label, model):
    rows = apps.get_model(app_label, model).objects.all()
    list(lock_domain_parent((makerspace.pk,), rows, role="lock_only", strength="update"))


def lock_tenant_child_rows(makerspace):
    """Level 5: machines, warranties, purchase rows, jobs, queues, notices, mail budget and messaging rows, before what hangs on them."""
    for app_label, model, tenant in (
        ("machines", "Machine", "makerspace"), ("warranty", "Warranty", "makerspace"),
        ("procurement", "ToBuyItem", "makerspace"), ("machines", "MachineServiceRequest", "makerspace"),
        ("machines", "ServiceQueue", "makerspace"), ("machines", "MachineOperator", "machine__makerspace"),
        ("notifications", "SpaceNotice", "makerspace"), ("operations", "CloudEmailReservation", "log__makerspace"),
        ("integrations", "MessagingDelivery", "makerspace"),
    ):
        if not apps.is_installed(f"apps.{app_label}"):
            continue
        lock_rows(apps.get_model(app_label, model).objects.filter(**{tenant: makerspace}))
    _clear_links_to_purged_rows(makerspace)


def lock_rows(rows):
    list(rows.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))


CHAT_CHANNELS = frozenset({"telegram", "slack", "mattermost", "discord", "webhook"})


def lock_purge_parents(makerspace, key):
    """Level 3, before the acting account: what the purge of one module or capability deletes or clears there."""
    if key in CHAT_CHANNELS | {"sms", "whatsapp"}:
        from apps.integrations.notification_privacy import lock_channel_purge_settings
        lock_channel_purge_settings(makerspace, key)
    if key in {"events", "event_reimbursements"}:
        from .purge_events_programme import lock_event_parents
        lock_event_parents(makerspace)
    if key == "bookings":
        from .module_purge_collectors_single_model import lock_booking_parents
        lock_booking_parents(makerspace)
    if key in {"events", "membership", "membership.id_programmes", "events.id_cards", "membership.staff_cards"}:
        _lock_parents(makerspace, "card_designs", "CardDesign")


def lock_purge_children(makerspace, key):
    """Level 5, after the acting account: rows the purge deletes or clears after their files, receipts and mail."""
    if key == "bookings":
        from .module_purge_collectors_single_model import lock_booking_rows
        lock_booking_rows(makerspace)
    if key == "events":
        # Also rows of other hosts: the purge clears by which space a person registered.
        registrations = apps.get_model("events", "EventRegistration").objects
        lock_rows(registrations.filter(Q(event__makerspace=makerspace) | Q(registered_via_makerspace=makerspace)))
    if key in PURGED_MAIL:
        # Deleting a mail record clears this link after its other links.
        lock_rows(apps.get_model("operations", "CloudEmailReservation").objects.filter(
            log__makerspace=makerspace, log__source_kind__in=PURGED_MAIL[key]))
    if key in CHAT_CHANNELS:
        # Deleting the channel clears the endpoint of its deliveries.
        lock_rows(apps.get_model("integrations", "NotificationDelivery").objects.filter(
            endpoint__configuration__makerspace=makerspace, endpoint__configuration__channel=key))
    if key == "machine_service":
        for model in ("MachineServiceRequest", "ServiceQueue"):
            lock_rows(apps.get_model("machines", model).objects.filter(makerspace=makerspace))


def _clear_links_to_purged_rows(makerspace):
    """Deleting a machine, pool, product or vendor would clear these links late, after document mail is locked.

    The caller holds every one of these rows and deletes them in the same transaction.
    """
    for app_label, model in (("bookings", "BookableSpace"), ("procurement", "ToBuyItem")):
        if not apps.is_installed(f"apps.{app_label}"):
            continue
        rows = apps.get_model(app_label, model)
        links = [field.name for field in rows._meta.concrete_fields
                 if field.many_to_one and field.remote_field.on_delete is SET_NULL
                 and field.related_model._meta.label != "accounts.User"]
        held = list(rows.objects.filter(makerspace=makerspace).order_by("pk").values_list("pk", flat=True))
        if held:
            rows.objects.filter(pk__in=held).update(**dict.fromkeys(links))
