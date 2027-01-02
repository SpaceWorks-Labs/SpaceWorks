"""Exact domain snapshots shared by D10 state matrices."""
from django.apps import apps
from django.db import connection

SNAPSHOT_EXEMPTIONS = {
    "accounts.DeviceGrant.last_used_at": "Native authentication updates this timestamp on reads/refusals; all grant authority remains hashed.",
}
ACTIVITY_EXEMPTIONS = {
    "accounts.DeviceActivityDay": "accounts.device_activity.record_device_activity records authenticated native reads before dispatch.",
    "accounts.ChannelUsageDay": "accounts.channel_usage.record_call may flush counts-only API telemetry during authentication.",
}


def snapshot(*, authenticated_read=False):
    """Fingerprint every installed product model, including outboxes and immutable history.

    DeviceGrant.last_used_at advances on reads/refusals; authority remains hashed.
    authenticated_read additionally excludes the two documented activity tables,
    never audit, grants, memberships or any other domain/authority rows.
    Django sessions/cache are not product models and are outside this snapshot.
    """
    quote, statements, result = connection.ops.quote_name, [], {}
    for model in apps.get_models(include_auto_created=True):
        if (not model.__module__.startswith("apps.") or not model._meta.managed
                or model._meta.proxy or model._meta.swapped):
            continue
        if authenticated_read and model._meta.label in ACTIVITY_EXEMPTIONS:
            continue
        row = "to_jsonb(t)"
        for field in model._meta.fields:
            if f"{model._meta.label}.{field.name}" in SNAPSHOT_EXEMPTIONS:
                row += " - '" + field.column + "'"
        statements.append(
            f"SELECT '{model._meta.label}', count(*), "
            f"md5(COALESCE(string_agg(({row})::text, '' ORDER BY t.{quote(model._meta.pk.column)}), '')) "
            f"FROM {quote(model._meta.db_table)} t")
    with connection.cursor() as cursor:
        for offset in range(0, len(statements), 128):
            cursor.execute(" UNION ALL ".join(statements[offset:offset + 128]))
            result.update({label: (count, digest) for label, count, digest in cursor.fetchall()})
    return result
