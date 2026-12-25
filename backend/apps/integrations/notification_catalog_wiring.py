"""COMP-1 (decision 976): the operational notice events the completeness audit found missing.

Seven events join families that already exist, so their tenant matrix cells, recipient picker, personal preferences and
default channels are the family's own (`DEFAULT_CHANNEL_STATE`; stock, maintenance, certifications and members all
default to the in-app inbox only, nothing external until a space opts in). Each one names:

* its family and event key (`FEATURE_EVENTS`);
* the narrower capability it needs on top of the family's module (`EVENT_SOURCES`; an override only ever narrows);
* its source kind, audiences and rooms (`ROWS`, read by `notification_catalog_legacy.descriptors`);
* whether it is personal only (never a staff room body) in `PERSONAL_ONLY`.

Booking problems (`bookings.issue_reported` / `issue_resolved`) were audited as missing but already have producers, so
they are not repeated here. Producers live in `apps/operations/notice_wiring.py` (and its sweep module).
"""

STOCK, MAINTENANCE, CERTIFICATIONS, MEMBERS = "stock", "maintenance", "certifications", "members"

# family -> events appended to `FEATURE_EVENTS`
EVENTS = {
    STOCK: ("consumable_low", "warranty_expiring", "stock_transfer"),
    # persona-fx-workshop F12: the assignee of a safety follow-up (producer: maintenance/incidents/action_notices.py).
    MAINTENANCE: ("work_order_assigned", "machine_downtime", "incident_action_assigned", "incident_action_due"),
    CERTIFICATIONS: ("supervised_session",),
    MEMBERS: ("day_pass_sold",),
}

# (family, event) -> module / capability the event needs (`a|b` is live while either is on)
EVENT_SOURCES = {
    (STOCK, "consumable_low"): "machines",
    (STOCK, "warranty_expiring"): "machines.warranty|inventory.warranty",
    (STOCK, "stock_transfer"): "stock_transfers",
    (MAINTENANCE, "work_order_assigned"): "machines.maintenance|inventory.maintenance|bookings.room_maintenance",
    (MAINTENANCE, "machine_downtime"): "machines",
    (MAINTENANCE, "incident_action_assigned"): "safety.incidents",
    (MAINTENANCE, "incident_action_due"): "safety.incidents",
    (CERTIFICATIONS, "supervised_session"): "machines.supervised_sessions",
    (MEMBERS, "day_pass_sold"): "membership.day_passes",
}

# source kind -> module key for `recipients_selection.feature_available` (None: the family's module does not apply)
SOURCE_MODULES = {
    "machines.consumable_low": "machines",
    "warranty.expiry": "machines.warranty|inventory.warranty",
    "operations.stock_transfer": "stock_transfers",
    "maintenance.work_order": "machines.maintenance|inventory.maintenance|bookings.room_maintenance",
    "machines.downtime": "machines",
    "maintenance.incident_action": "safety.incidents",
}

# (family, event, source kind, audience, media, rooms, transport, quiet_hours) -- see `notification_catalog_legacy.group`
_PERSONAL = ("email", "in_app", "native_push", "telegram", "slack", "mattermost", "discord")
ROWS = (
    (STOCK, "consumable_low", "machines.consumable_low", "staff", _PERSONAL, True, "envelope", True),
    (STOCK, "warranty_expiring", "warranty.expiry", "staff", _PERSONAL, True, "envelope", True),
    (STOCK, "stock_transfer", "operations.stock_transfer", "staff", _PERSONAL, True, "envelope", True),
    (MAINTENANCE, "work_order_assigned", "maintenance.work_order", "requester", _PERSONAL, False, "envelope", True),
    (MAINTENANCE, "machine_downtime", "machines.downtime", "staff", _PERSONAL, True, "envelope", True),
    (MAINTENANCE, "incident_action_assigned", "maintenance.incident_action", "requester", _PERSONAL, False, "envelope", True),
    (MAINTENANCE, "incident_action_due", "maintenance.incident_action", "requester", _PERSONAL, False, "envelope", True),
    (CERTIFICATIONS, "supervised_session", "machines.supervised_session", "requester", _PERSONAL, False, "envelope", True),
    (MEMBERS, "day_pass_sold", "membership.day_pass", "staff", _PERSONAL, False, "envelope", True),
)

# Notices addressed to one person: never a staff room body.
PERSONAL_ONLY = frozenset({(MAINTENANCE, "work_order_assigned"), (CERTIFICATIONS, "supervised_session"),
                           (MAINTENANCE, "incident_action_assigned"), (MAINTENANCE, "incident_action_due")})

# Staff chat templates: ids and a name only (never a member's details).
CHAT_FIELDS = {
    (STOCK, "consumable_low"): (), (STOCK, "warranty_expiring"): (), (STOCK, "stock_transfer"): (),
    (MAINTENANCE, "machine_downtime"): (), (MEMBERS, "day_pass_sold"): (),
}
