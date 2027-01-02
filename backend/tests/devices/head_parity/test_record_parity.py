"""Opt-in real HTTP recording against either checkout's signed endpoints."""

import base64
import json
import os
import secrets
import sys
import uuid
import zipfile
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone as utc
from pathlib import Path
from random import Random

import pytest
from django.apps import apps
from django.core.cache import cache
from django.db import connection, models, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.devices import protocol
from apps.evidence.storage import EvidenceValidationResult
from config.throttles import FixedWindowRateThrottle
from tests.devices.head_parity import world
from tests.devices.head_parity.cases import Case, EPOCH, cases, gates, routes, target_kinds
from tests.devices.head_parity.normalization import ID_ONLY_MODELS, CaseIds

RECORD_PATH = os.environ.get("HEAD_PARITY_RECORD")
pytestmark = [
    pytest.mark.skipif(not RECORD_PATH, reason="Set HEAD_PARITY_RECORD to a fresh JSONL path"),
    pytest.mark.django_db,
    pytest.mark.area_devices,
]
NOW = datetime.fromtimestamp(EPOCH, tz=utc.utc)


def _selected_routes():
    selected = routes()
    requested = os.environ.get("HEAD_PARITY_ROUTES")
    if requested is not None:
        wanted = {value.strip() for value in requested.split(",")}
        unknown = wanted - {route.id for route in selected}
        if unknown:
            raise ValueError(f"Unknown HEAD_PARITY_ROUTES IDs: {', '.join(map(repr, sorted(unknown)))}")
        selected = tuple(route for route in selected if route.id in wanted)
    limit = os.environ.get("HEAD_PARITY_LIMIT")
    if limit is not None:
        if not limit.isascii() or not limit.isdecimal() or int(limit) < 1:
            raise ValueError("HEAD_PARITY_LIMIT must be a positive integer")
        selected = selected[:int(limit)]
    return selected


# Shared business state. Auth nonces, audit MACs and internal receipt provenance
# vary independently of the signed contract. Audit actions are counted below.
PROJECTIONS = {
    "devices.Device": "id last_seen_at offline_since offline_notified_at",
    "devices.DeviceCommand": "id device_id kind status attempts lease_token_digest lease_expires_at acknowledged_at last_error_code",
    "devices.DeviceEvent": "device_id event_type",
    "devices.PrinterJob": "id device_id state external_job_id telemetry_state progress_percent reported_at",
    "devices.LabelPrintCommand": "id result result_code completed_at",
    "devices.LabelPrintResult": "id label_command_id operation_id outcome result_code response_result response_command_status",
    "devices.AdapterProfile": "device_id adapter_kind capabilities config_version health health_at",
    "devices.AdapterBinding": "id device_id enabled capabilities",
    "devices.AdapterStatus": "binding_id state payload observed_at received_at",
    "devices.AdapterCommand": "id binding_id status attempts lease_token_digest lease_expires_at result_code completed_at",
    "devices.AdapterEvent": "binding_id operation_id event_type data",
    "devices.AdapterWatch": "id binding_id status signals recording_key recording_size_bytes recording_expires_at",
    "devices.AdapterArtifact": "id binding_id operation_id status kind content_type object_key size_bytes",
    "devices.AdapterConfigVersion": "device_id version ack_outcome ack_detail acked_at",
    "devices.AdapterUsageLog": "binding_id operation_id active_minutes idle_minutes outcome error_code",
    "devices.AdapterAccessLog": "device_id binding_id operation_id allowed reason session_id_snapshot offline",
    "devices.AdapterTelemetryPoint": "binding_id series ts resolution avg min max n",
    "devices.PrinterStatusSnapshot": "device_id state observed_at received_at",
    "machines.MachineServiceRequest": "id status",
    "machines.MachineSession": "id machine_id member_id ended_at duration_minutes stop_reason",
    "hardware_requests.PublicToolLoan": "id status",
    "inventory.InventoryProduct": "id available_quantity reserved_quantity issued_quantity",
    "boxes.QrScanEvent": "qr_code_id context",
    "evidence.EvidencePhoto": "id object_key evidence_type uploaded_by_id",
    "audit.AuditLog": "action",
}


@contextmanager
def rollback():
    # Observe request-local effects before rollback. Post-commit delivery and
    # storage callbacks are outside this recorder's projections.
    with transaction.atomic():
        yield
        transaction.set_rollback(True)


@pytest.fixture
def controls(monkeypatch, settings):
    settings.SECRET_KEY = "head-parity-fixture-signing-key"
    settings.LANGUAGE_CODE = "en-us"
    settings.LANGUAGES = [("en", "English")]
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.ADAPTER_TURN_URLS = []
    settings.ADAPTER_CACHE_KEY_VERSION = 1
    settings.CACHES = {
        key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"head-parity-{key}"}
        for key in settings.CACHES
    }
    monkeypatch.setattr(FixedWindowRateThrottle, "allow_request", lambda *_: True)
    real_now, random_uuid = timezone.now, uuid.uuid4
    rng = Random()

    def next_uuid():
        return uuid.UUID(int=rng.getrandbits(128), version=4)

    def default_uuid(field):
        return next_uuid() if field.default is random_uuid else get_uuid_default(field)

    def default_datetime(field):
        return NOW if field.default is real_now else get_datetime_default(field)

    def fixed_zip(archive, member, data, *args, **kwargs):
        if isinstance(member, str):
            member = zipfile.ZipInfo(member, NOW.timetuple()[:6])
            member.compress_type = archive.compression
            member.external_attr = 0o600 << 16
        return write_zip(archive, member, data, *args, **kwargs)

    get_uuid_default = models.UUIDField.get_default
    get_datetime_default = models.DateTimeField.get_default
    write_zip = zipfile.ZipFile.writestr
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    monkeypatch.setattr(models.UUIDField, "get_default", default_uuid)
    monkeypatch.setattr(models.DateTimeField, "get_default", default_datetime)
    monkeypatch.setattr(uuid, "uuid4", next_uuid)
    monkeypatch.setattr(world, "uuid4", next_uuid)
    monkeypatch.setattr(secrets, "token_hex", lambda size: rng.randbytes(size).hex())
    monkeypatch.setattr(secrets, "token_urlsafe", lambda size: protocol.b64url_encode(rng.randbytes(size)))
    monkeypatch.setattr(zipfile.ZipFile, "writestr", fixed_zip)

    def presign(*_args, **_kwargs):
        return {"url": "https://storage.test/upload", "fields": {}}

    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_args, **_kwargs: EvidenceValidationResult(size=123, content_type="image/png"))
    monkeypatch.setattr("apps.hardware_requests.self_checkout_contact.presigned_upload", presign)
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", presign)
    monkeypatch.setattr("apps.devices.services_adapter_recording._presign", presign)
    return rng.seed


def _snapshot(spaces):
    # One round trip per request. ORM-generated projections keep the field and
    # tenant column mapping the same as the models in the checkout under test.
    queries, params = [], []
    for label, names in {**PROJECTIONS, **dict.fromkeys(ID_ONLY_MODELS, "id")}.items():
        model = apps.get_model(label)
        rows = model._base_manager.filter(makerspace_id__in=spaces).order_by().values(*names.split())
        sql, arguments = rows.query.sql_with_params()
        queries.append(f"SELECT %s AS kind, row_to_json(projected)::text FROM ({sql}) AS projected")
        params.extend((label, *arguments))
    with connection.cursor() as cursor:
        cursor.execute(" UNION ALL ".join(queries), params)
        values = cursor.fetchall()
    snapshot = {}
    for kind, raw in values:
        row = json.loads(raw)
        if kind == "devices.AdapterEvent":
            row["data"].pop("_device_receipt", None)
        snapshot.setdefault(kind, []).append(row)
    return snapshot


def _changes(before, after):
    changes = {}
    for kind in sorted(before.keys() | after.keys()):
        old, new = before.get(kind, Counter()), after.get(kind, Counter())
        if old != new:
            changes[kind] = {
                "removed": [json.loads(row) for row in sorted((old - new).elements())],
                "added": [json.loads(row) for row in sorted((new - old).elements())],
            }
    return changes


def _cache_state(route, ident, response=None):
    if route.family == "watch":
        return cache.get(f"adapter-frame:{ident}")
    if route.family == "kiosk":
        return cache.get(world.KEY.format(ident)) is not None
    data = getattr(response, "data", None)
    if route.name == "adapter-kiosk-start" and isinstance(data, dict):
        session = data.get("session_id")
        if session is not None:
            return cache.get(world.KEY.format(session)) is not None
    return None


@dataclass(frozen=True)
class Scenario:
    signer: world.Signer
    ident: object
    extra: dict
    spaces: tuple
    members: tuple
    kiosk_key: str | None
    kiosk_session: dict | None

    def restore_cache(self):
        cache.clear()
        if self.kiosk_session is not None:
            cache.set(self.kiosk_key, self.kiosk_session, 1200)


def _fixtures(route, kind, client, seed_random):
    seed_random(f"{route.id}/{kind}/fixtures")
    cache.clear()
    home, other = (world.space_for(f"head-parity-{name}") for name in ("home", "other"))
    signer, foreign = (world._signer(space, route.credential) for space in (home, other))
    member, other_member = (world.member_for(space, route) for space in (home, other))
    ident, extra = world.seed(route, kind, signer, foreign, member, other_member, client)
    if set(extra) != set(world.kiosk_probes(route)):
        raise ValueError("Fixture did not supply the declared kiosk probes")
    kiosk_key = world.KEY.format(ident) if route.family == "kiosk" else None
    return Scenario(signer, ident, extra, (home.pk, other.pk), (member.pk, other_member.pk),
                    kiosk_key, cache.get(kiosk_key) if kiosk_key is not None else None)


def _exception(error):
    return {"class": type(error).__qualname__, "message": str(error)}


def _harness_error(case_id, phase, error):
    return {"case_id": case_id, "harness_error": {"phase": phase, **_exception(error)}}


def _record(case, scenario, client, before, seed_random):
    try:
        with rollback():
            seed_random(case.id)
            scenario.restore_cache()
            cache_before = _cache_state(case.route, scenario.ident)
            nonce = protocol.b64url_encode(uuid.uuid5(uuid.NAMESPACE_URL, case.id).bytes)
            signer = scenario.signer
            if case.probe == "wrong-signature":
                signer = world.Signer(signer.device, bytes(32))
            payload = scenario.extra.get(case.probe, case.payload)
            response = world.send(client, signer, case.route, scenario.ident, payload, nonce=nonce)
            if response.exc_info is not None:
                return {"case_id": case.id, "exception": _exception(response.exc_info[1])}
            after = _snapshot(scenario.spaces)
            ids = CaseIds(scenario.spaces, scenario.members, before, after)
            side_effects = _changes(ids.effects(before, PROJECTIONS), ids.effects(after, PROJECTIONS))
            cache_after = _cache_state(case.route, scenario.ident, response)
            if cache_before != cache_after:
                side_effects["cache"] = {"before": cache_before, "after": cache_after}
            body = response.content
            if response.get("Content-Type", "").split(";", 1)[0] == "application/json":
                body = ids.body(body)
            return {"case_id": case.id, "status": response.status_code,
                    "body_bytes_b64": base64.b64encode(body).decode("ascii"), "side_effects": side_effects}
    except Exception as error:
        return _harness_error(case.id, "capture", error)


def _record_gate(gate, probes, scenario, client, seed_random):
    try:
        with rollback():
            space = scenario.signer.device.makerspace
            space.refresh_from_db()
            world.switch_off(space, gate)
            before = _snapshot(scenario.spaces)
            return [_record(case, scenario, client, before, seed_random) for case in probes]
    except Exception as error:
        return [_harness_error(case.id, "gate", error) for case in probes]


def _record_target(route, kind, client, seed_random):
    matrix = {}
    for gate in gates(route):
        kiosk = (Case(route, gate, kind, probe, None) for probe in world.kiosk_probes(route))
        matrix[gate] = (*cases(route, gate, kind), *kiosk)
    try:
        with rollback():
            scenario = _fixtures(route, kind, client, seed_random)
            return [row for gate, probes in matrix.items()
                    for row in _record_gate(gate, probes, scenario, client, seed_random)]
    except Exception as error:
        return [_harness_error(case.id, "fixtures", error) for probes in matrix.values() for case in probes]


def test_record_parity(controls):
    client = APIClient(HTTP_ACCEPT_LANGUAGE="en", raise_request_exception=False)
    path = Path(RECORD_PATH)
    harness_failures = 0
    first_failure = None
    # Append complete rows. The comparator detects repeated IDs if a path was reused.
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        for route in _selected_routes():
            count = 0
            for kind in target_kinds(route):
                for row in _record_target(route, kind, client, controls):
                    try:
                        encoded = json.dumps(row, sort_keys=True)
                    except (TypeError, ValueError) as error:
                        row = _harness_error(row["case_id"], "encoding", error)
                        encoded = json.dumps(row, sort_keys=True)
                    if "harness_error" in row:
                        harness_failures += 1
                        if first_failure is None:
                            first_failure = row
                    stream.write(encoded + "\n")
                    count += 1
                stream.flush()
            print(f"head_parity {route.id}: {count} cases", file=sys.stderr, flush=True)
    if harness_failures:
        pytest.fail(f"Recorder failed to capture {harness_failures} cases. First failure: {first_failure!r}")
