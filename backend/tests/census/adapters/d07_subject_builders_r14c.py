"""Lane C (admin_api, accounts, audit, integrations) path bindings and subjects for the D07 role census (decision 1066).

Same pattern as `d07_subject_builders_r13`: `BUILDERS` are chained into `d07_state_builders.BUILDERS`; each is
`fn(operation, world) -> path bindings` (`{}` when the operation is not its family). A path value that selects WHICH contract
a route family applies (the email stream, the settings domain) is a constant here, with the reason, because the row names that
one gate; a different value would be a different row. Body facts are in `d07_route_inputs_r14c`.

* email templates: the stream picks the actions (`views_email_templates_common.STREAM_ACTIONS`). The default-template routes bind
  `membership` (manage_makerspace only: no settings module, no capability, the module is on in the census world); the machine-type
  routes only exist for `printing` / `maintenance`, so they bind `maintenance` (manage_machines | manage_makerspace).
* domain settings: `bookings` -> manage_bookings (`makerspaces.domain_settings.DOMAINS`).
* MFA reset: the target is a REAL staff-track membership of another person whose only authority is in this space and who is not a
  Space Manager (`mfa_reset.rule_for`), so the Space Manager control succeeds; found-or-created once per module world.
"""
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

EMAIL_SPACE = {"admin-email-template-detail", "admin-email-template-reset"}
EMAIL_TYPE = {"admin-machine-type-email-template-detail", "admin-machine-type-email-template-reset"}


def first_key(stream, audience):
    from apps.integrations.email_templates_registry import REGISTRY
    keys = sorted(key for (s, a, key) in REGISTRY if s == stream and a == audience)
    if not keys:
        raise UnsupportedAdapter(f"no email template registered for {stream}/{audience}")
    return keys[0]


def email_coordinates(operation):
    """(stream, audience, key) of the email-template family the operation belongs to, or None."""
    name = operation.bare_name
    if name in EMAIL_SPACE or name == "admin-email-template-preview":
        return "membership", "staff", first_key("membership", "staff")
    if name in EMAIL_TYPE:
        return "maintenance", "staff", first_key("maintenance", "staff")
    return None


# bulk decision routes: url name -> (decision in the path, model label of the pending row the batch decides)
BULK_DECISION = {"admin-bulk-requests": "accept", "admin-bulk-bookings": "approve", "admin-bulk-event-registrations": "approve"}
BULK_MODEL = {"admin-bulk-requests": "hardware_requests.HardwareRequest", "admin-bulk-bookings": "bookings.Booking",
              "admin-bulk-event-registrations": "events.EventRegistration"}
# url name -> channel of the ChannelConfiguration the chat-provider routes read (`notification_*_views`)
CHANNEL_ROUTES = {"notification-discord-install": ("discord", "discord"), "notification-mattermost-install": ("mattermost", "mattermost"),
                  "notification-slack-install": ("slack", "slack"), "whatsapp-twilio-template-refresh": ("whatsapp", "twilio")}


def bulk_row(world, name):
    """A row a bulk decision can really decide: a PENDING one made through the production writer or the model default."""
    from django.apps import apps
    from tests.census.adapters.d07_models import local_row
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    from tests.census.adapters.d07_inline_superadmin import INLINE_SUPERADMIN  # noqa: F401  (kept next to the other lane C tables)
    row = local_row(apps.get_model(BULK_MODEL[name]), world)
    if name == "admin-bulk-requests":
        # `accept_request(accepted=None)` accepts what was requested: the request needs at least one line.
        from apps.hardware_requests.models import HardwareRequestItem
        from apps.inventory.models import InventoryProduct
        if not HardwareRequestItem.objects.filter(request=row).exists():
            product = local_row(InventoryProduct, world)
            HardwareRequestItem.objects.create(request=row, product=product, requested_quantity=1)
    elif name == "admin-bulk-bookings":
        from datetime import timedelta
        from django.utils import timezone
        from apps.bookings import services
        from apps.bookings.models import Booking, BookableSpace
        pending = Booking.objects.filter(space__makerspace=world.space, name="D07 bulk").first()
        if pending is None:
            space = local_row(BookableSpace, world)
            start = (timezone.now() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
            from apps.tenant_migration.gate_runtime import boundary_tenant_write
            with boundary_tenant_write(world.space.pk):
                pending = services.create_booking(space, name="D07 bulk", email="d07-bulk@example.test", phone="123",
                                                  starts_at=start, ends_at=start + timedelta(hours=1))
        row = pending
    elif name == "admin-bulk-event-registrations":
        from apps.events.models import Event, EventRegistration
        from tests.events.checkin_helpers import register
        event = row.event
        Event.objects.filter(pk=event.pk).update(registration_requires_approval=True)
        pending = EventRegistration.objects.filter(event=event, email="d07-bulk@example.test").first()
        if pending is None:
            pending = register(event, None, status=EventRegistration.Status.PENDING_APPROVAL, email="d07-bulk@example.test")
        row = pending
    if row is None:
        raise UnsupportedAdapter(f"{name}: no pending row")
    return row


def channel_config(operation, world):
    spec = CHANNEL_ROUTES.get(operation.bare_name)
    if spec is None:
        return {}
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        ChannelConfiguration.objects.get_or_create(
            makerspace=world.space, channel=spec[0], defaults={"provider": spec[1], "enabled": True, "room_enabled": True})
    return {}


def route_paths(operation, world):
    name = operation.bare_name
    if name == "admin-makerspace-domain-settings":
        return {"domain": "bookings"}
    if name == "admin-makerspace":
        return {"pk": world.space.pk}  # `MakerspaceDetailView` is keyed by the makerspace itself (its queryset is Makerspace)
    if name in BULK_DECISION:
        return {"decision": BULK_DECISION[name]}
    if name in EMAIL_SPACE:
        stream, audience, key = email_coordinates(operation)
        return {"stream": stream, "audience": audience, "key": key}
    if name in EMAIL_TYPE:
        from apps.machines.models import MachineType
        stream, audience, key = email_coordinates(operation)
        kind = (MachineType.objects.filter(makerspace=world.space).order_by("pk").first()
                or MachineType.objects.filter(makerspace__isnull=True).order_by("pk").first())
        if kind is None:
            raise UnsupportedAdapter("no machine type in the census world for the type email-template routes")
        return {"stream": stream, "audience": audience, "key": key, "machine_type_id": kind.pk}
    return {}


def mfa_target(operation, world):
    if operation.bare_name != "admin-staff-roles-mfa-reset":
        return {}
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import staff_account
    username = "d07c-mfa-target"
    user = User.objects.filter(username=username).first() or staff_account(world.space, username, "inventory_manager")
    row = MakerspaceMembership.staff_tracks.filter(user=user, makerspace=world.space).first()
    if row is None:
        raise UnsupportedAdapter("the MFA-reset target has no staff-track membership in the home space")
    return {"membership_id": row.pk}


# One audit row per area namespace (`audit.areas.NAMESPACE_AREAS`), so every role that reads the audit log or the activity feed
# sees a non-empty page of ITS area (the control page needs a result witness for every admitted role).
AUDIT_ACTIONS = ("request.d07census", "box.d07census", "event.d07census", "booking.d07census", "shop.d07census",
                 "donation.d07census", "member.d07census", "payment.d07census", "machine.d07census", "issue.d07census",
                 "makerspace.d07census")


def audit_rows(operation, world):
    if operation.bare_name not in {"admin-audit-logs", "admin-activity"} or operation.method != "GET":
        return {}
    from apps.audit import services as audit
    from apps.audit.models import AuditLog
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    if not AuditLog.objects.filter(makerspace=world.space, action="request.d07census").exists():
        with boundary_tenant_write(world.space.pk):
            from apps.machines.models import MachineType
            kind = MachineType.objects.filter(makerspace=world.space).order_by("pk").first()
            for action in AUDIT_ACTIONS:  # a machine row names its type, or a type-scoped Machine Manager cannot reach it
                meta = {"machine_type_id": kind.pk} if kind is not None and action.startswith("machine.") else {}
                audit.record(world.actor, action, makerspace=world.space, meta=meta)
    return {}


def api_key_rows(operation, world):
    """The list shows the CALLER's own requests, so every staff-track member of the home space needs one (the witness)."""
    if operation.bare_name != "admin-api-key-requests" or operation.method != "GET":
        return {}
    from apps.apiclients.models import ApiKeyRequest
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        for member in MakerspaceMembership.staff_tracks.filter(makerspace=world.space, status="active").select_related("user"):
            ApiKeyRequest.objects.get_or_create(
                requester=member.user, makerspace=world.space, label="D07 census",
                defaults={"reason": "census", "allowed_origins": ["https://d07-census.example.com"]})
    return {}


BUILDERS = (route_paths, mfa_target, audit_rows, api_key_rows, channel_config)
