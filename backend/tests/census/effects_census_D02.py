"""Exact persistent-effect fingerprints, including money, audit and outbound rows."""
from functools import lru_cache
from uuid import UUID

from django.apps import apps
from django.db import connection
from django.utils import timezone

# These are NOT operation exemptions. Every signed retry has a fresh transport
# nonce; its exact +1 admission count is asserted separately in adapter tests.
EXEMPTIONS = {
    "devices.DeviceRequestNonce": "One fresh signed transport nonce is intentionally persisted per admitted retry; asserted separately.",
    "accounts.DeviceGrant.last_used_at": "authentication_device.py:68 heartbeats the authenticated native grant on every request; only that exact row/column is normalized and its timestamp is asserted.",
    "accounts.ChannelUsageDay.count": "d02_telemetry proves exactly +1 on the authenticated call row and, for successful configured POSTs, its flow row; every other row/column is preserved (573/576).",
}


class Snapshot(dict):
    """Keep deferred work as well as persisted rows: callbacks have not run yet."""

    def __init__(self):
        super().__init__()
        self.callbacks = tuple(id(callback[1]) for callback in connection.run_on_commit)


@lru_cache(maxsize=32)
def statements(signed, native_grant, telemetry_rows=(), device_heartbeat=None):
    quote, sql = connection.ops.quote_name, []
    for model in apps.get_models(include_auto_created=True):
        meta = model._meta
        if (not model.__module__.startswith("apps.") or not meta.managed
                or meta.proxy or meta.swapped or (signed and meta.label in EXEMPTIONS)):
            continue
        row = "to_jsonb(t)"
        if device_heartbeat is not None and meta.label == "devices.Device":
            row = (f"CASE WHEN t.{quote(meta.pk.column)} = '{UUID(str(device_heartbeat))}'::uuid "
                   "THEN to_jsonb(t) - 'last_seen_at' ELSE to_jsonb(t) END")
        if native_grant is not None and meta.label == "accounts.DeviceGrant":
            # Preserve every other field and every other grant byte-for-byte.
            row = (f"CASE WHEN t.{quote(meta.pk.column)} = '{UUID(str(native_grant))}'::uuid "
                   "THEN to_jsonb(t) - 'last_used_at' ELSE to_jsonb(t) END")
        if telemetry_rows and meta.label == "accounts.ChannelUsageDay":
            selected = ",".join(str(int(pk)) for pk in telemetry_rows)
            row = (f"CASE WHEN t.{quote(meta.pk.column)} IN ({selected}) "
                   "THEN to_jsonb(t) - 'count' ELSE to_jsonb(t) END")
        sql.append(
            f"SELECT '{meta.label}', count(*), "
            f"md5(COALESCE(string_agg(({row})::text, '' ORDER BY t.{quote(meta.pk.column)}), '')) "
            f"FROM {quote(meta.db_table)} t")
    return tuple(sql)


def effects(*, signed=False, native_grant=None, telemetry=None, device_heartbeat=None):
    """Hash raw rows, including encrypted columns and automatically created M2Ms.

    The model registry discovers new side-effect tables automatically. Batching
    avoids one network round trip per table; no PII is returned in failure output.
    Native auth has an exact heartbeat contract. Factory HTTP telemetry has an
    exact selected-row +1 assertion per call before normalizing only its count.
    No domain, money, audit or provider-webhook row is excluded.
    """
    telemetry_row = telemetry.row_id if telemetry is not None else None
    if telemetry is not None:
        assert telemetry_row is not None, "Observe the successful first request before taking its snapshot"
    telemetry_rows = tuple(sorted(telemetry.observed_calls)) if telemetry is not None else ()
    result, sql = Snapshot(), statements(signed, native_grant, telemetry_rows, device_heartbeat)
    with connection.cursor() as cursor:
        for offset in range(0, len(sql), 128):
            cursor.execute(" UNION ALL ".join(sql[offset:offset + 128]))
            result.update({label: (count, digest) for label, count, digest in cursor.fetchall()})
    result.native_grant = native_grant
    result.telemetry = telemetry
    result.device_heartbeat = device_heartbeat
    if signed:
        from apps.devices.models import DeviceRequestNonce
        result.nonces = {row["id"]: row for row in DeviceRequestNonce.objects.values()}
    if telemetry is not None:
        from apps.accounts.models_activity import ChannelUsageDay
        result.telemetry_count = dict(ChannelUsageDay.objects.filter(pk__in=telemetry_rows).values_list("pk", "count"))
        result.telemetry_calls = dict(telemetry.observed_calls)
    if native_grant is not None:
        from apps.accounts.models_devices import DeviceGrant
        result.heartbeat = DeviceGrant.objects.values_list("last_used_at", flat=True).get(pk=native_grant)
    result.observed_at = timezone.now()
    return result


def fresh_nonce(before, after):
    """Exactly one admission, preserving every existing nonce's identity and values."""
    added = after.nonces.keys() - before.nonces.keys()
    assert len(added) == 1, "A signed retry must admit exactly one fresh nonce"
    assert {pk: after.nonces[pk] for pk in before.nonces.keys() & after.nonces.keys()} == before.nonces
    row = after.nonces[next(iter(added))]
    assert before.observed_at <= row["claimed_at"] <= after.observed_at
    if before.device_heartbeat is not None:
        assert row["device_id"] == before.device_heartbeat


def unchanged(before, *, signed=False):
    after = effects(signed=signed, native_grant=before.native_grant, telemetry=before.telemetry,
                    device_heartbeat=before.device_heartbeat)
    if signed:
        fresh_nonce(before, after)
    if before.telemetry is not None:
        assert after.telemetry_count.keys() == before.telemetry_count.keys()
        assert {pk: after.telemetry_count[pk] - count for pk, count in before.telemetry_count.items()} == {
            pk: after.telemetry_calls[pk] - calls for pk, calls in before.telemetry_calls.items()}
    if before.native_grant is not None:
        assert before.heartbeat <= before.observed_at
        assert before.observed_at <= after.heartbeat <= after.observed_at, "Native retry did not heartbeat its own grant"
    assert after.callbacks == before.callbacks, "Replay enqueued extra on_commit work (mail, task or provider dispatch)"
    assert after == before, {label: (before.get(label), after.get(label))
                             for label in before.keys() | after.keys() if before.get(label) != after.get(label)}
