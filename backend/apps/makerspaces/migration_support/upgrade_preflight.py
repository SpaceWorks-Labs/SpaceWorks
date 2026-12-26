"""Old data that a migration would refuse, asked before the update closes the site. Reads only.

A published release before 1.0.0 is a 0.9.x one. From there these migrations can refuse because of rows that
are already in the database:
- ``makerspaces.0092_fixed_roles_data``: a notification rule names a custom or obsolete role;
- ``events.0043_events_programme_backfills``: one person holds two live places at one event;
- ``accounts.0042_deployment_app_identity``: two approved apps for the whole server on one platform;
- ``backup.0034_main_component_only``: records of per-space parts of old archives.
``tests/test_upgrade_migration_ledger.py`` fails for a new migration that could refuse and is not looked at.
"""

from django.apps import apps
from django.db.migrations.recorder import MigrationRecorder

from apps.makerspaces.migration_support.fixed_roles_projection import build_projection
from apps.makerspaces.migration_support.fixed_roles_snapshot import PRE_SCHEMA_FIELDS, read_snapshot
from apps.makerspaces.migration_support.upgrade_preflight_records import duplicate_app_problems, old_archive_problems

# The statuses that events.0043 counts.
LIVE = "('pending_approval', 'registered', 'waitlisted', 'attended')"
DUPLICATE_PLACES = f"""
    SELECT r.event_id, e.title, u.username, r.id, r.status
    FROM events_eventregistration r
    JOIN events_event e ON e.id = r.event_id
    JOIN accounts_user u ON u.id = r.member_id
    WHERE r.status IN {LIVE} AND EXISTS (
        SELECT 1 FROM events_eventregistration o
        WHERE o.event_id = r.event_id AND o.member_id = r.member_id AND o.id <> r.id AND o.status IN {LIVE})
    ORDER BY r.event_id, u.username, r.id
"""


def role_rule_problems(snapshot):
    refused = build_projection(snapshot)["refused_recipient_rules"]
    if not refused:
        return []
    spaces = {row["id"]: row["name"] for row in snapshot["makerspaces.Makerspace"]}
    return [
        "Notification rules that send to a custom or old role. In the current app, open the notification "
        "settings of the space and change each rule to a built-in role or to named people, or remove it:",
        *(f"  rule {row['id']}, space {spaces.get(row['makerspace_id'], row['makerspace_id'])}: "
          f"{row['feature']} / {row['event']} to the role {row['role_name']}" for row in refused),
    ]


def duplicate_place_problems(cursor):
    cursor.execute(DUPLICATE_PLACES)
    rows = cursor.fetchall()
    if not rows:
        return []
    return [
        "People with two places at one event. In the current app, open the registrations of the event and cancel "
        "the extra place (keep the one marked attended). The app cannot cancel a place marked attended: if both "
        "are, stop here (nothing is changed, the current release keeps running) and report it to the project:",
        *(f"  event {event} ({title}): {username}, registration {pk} ({status})"
          for event, title, username, pk, status in rows),
    ]


# Short addresses this release took for its own pages (``public_profile_reserved``).
NEWLY_RESERVED = ("certificates", "confirm-contact", "donate", "firebase-alerts", "reauth")
HELD_ADDRESSES = f"""
    SELECT h.handle, m.name, o.name, u.username
    FROM makerspaces_publichandle h
    LEFT JOIN makerspaces_makerspace m ON m.id = h.makerspace_id
    LEFT JOIN organizations_organization o ON o.id = h.organization_id
    LEFT JOIN accounts_user u ON u.id = h.user_id
    WHERE LOWER(h.handle) IN ({", ".join(f"'{name}'" for name in NEWLY_RESERVED)})
    ORDER BY h.handle
"""


def held_address_warnings(cursor):
    cursor.execute(HELD_ADDRESSES)
    rows = cursor.fetchall()
    if not rows:
        return []
    return [
        "Warning (the update goes on): these short addresses are now pages of the app, so /<address> no "
        "longer shows their holder. Choose another short address for each after the update:",
        *(f"  /{handle}: " + (f"space {space}" if space else f"organization {organization}" if organization
                               else f"person {username}") for handle, space, organization, username in rows),
    ]


def upgrade_warnings(connection):
    """Lines worth reading that stop nothing."""
    if "makerspaces_publichandle" not in set(connection.introspection.table_names()):
        return []
    with connection.cursor() as cursor:
        return held_address_warnings(cursor)


def upgrade_problems(connection):
    """Lines that name each row and what to do about it; empty when the migrations can run."""
    applied = MigrationRecorder(connection).applied_migrations()
    tables = set(connection.introspection.table_names())
    lines = []
    if ("makerspaces", "0092_fixed_roles_data") not in applied and "makerspaces_makerspacerole" in tables:
        models = {label: apps.get_model(label) for label in PRE_SCHEMA_FIELDS}
        lines += role_rule_problems(read_snapshot(models, connection))
    if ("events", "0043_events_programme_backfills") not in applied and "events_eventregistration" in tables:
        with connection.cursor() as cursor:
            lines += duplicate_place_problems(cursor)
    for migration, table, problems in (
        (("accounts", "0042_deployment_app_identity"), "accounts_nativeappregistration", duplicate_app_problems),
        (("backup", "0034_main_component_only"), "backup_backupartifactcomponent", old_archive_problems),
    ):
        if migration not in applied and table in tables:
            with connection.cursor() as cursor:
                lines += problems(cursor)
    return lines
