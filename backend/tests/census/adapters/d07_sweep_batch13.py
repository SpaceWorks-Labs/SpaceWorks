"""Tenant-local request facts and witnesses for D07 batch 13."""
from contextlib import contextmanager
from dataclasses import replace
from functools import partial

from tests.census.adapters.d07_subject_builders_r13 import ANALYTICS_PREVIEW_KEY


VOLUNTEER = ("admin-volunteer-hours", "POST")
PRESIGN = ("admin-walk-in-file-presign", "POST")
COMPLETE = ("admin-walk-in-file-complete", "POST")
FILES = {PRESIGN, COMPLETE}
CASH = ("billing-cash-handover", "POST")
GSTIN = ("billing-tax-gstin", "POST")
CHANNEL = ("contract-channel", "GET")
CONFIGURE = ("contract-channel", "PATCH")
PING = ("contract-test", "POST")
EXPORT = ("data-export-list-create", "GET")
DECISIONS = ("admin-adapter-access-decisions", "GET")
AIM = ("admin-adapter-aim", "POST")
GENERIC = ("analytics-generic", "GET")
SUMMARY = ("analytics-summary", "GET")
DAMAGE = ("analytics-damaged-lost", "GET")
LENDING = ("analytics-most-lent", "GET")
SCANS = ("analytics-qr-scans", "GET")
REPORTS = {GENERIC, SUMMARY, DAMAGE, LENDING, SCANS}
GST_NUMBER = "27AAPFU0939F1ZV"
CASES = FILES | REPORTS | {VOLUNTEER, CASH, GSTIN, CHANNEL, CONFIGURE, PING, EXPORT, DECISIONS, AIM}
IO_CASES = FILES | {PING, LENDING}


@contextmanager
def io(case):
    if case in FILES:
        from tests.census.adapters.d07_sweep_batch02_rows import application_file_io

        with application_file_io() as store:
            yield store
    elif case == LENDING:
        # 1290 sweep: issue through the real evidence workflow before querying the issue cohort; backend/apps/hardware_requests/handover_workflow.py:91-145 and backend/apps/operations/reports_ab_loans.py:18-37
        from tests.census.adapters.d07_sweep_batch02_rows import return_evidence_io

        with return_evidence_io() as store:
            yield store
    elif case == PING:
        # 1290 sweep: answer only the outbound Bot API call, keeping provider resolution and module gates live; backend/apps/integrations/notification_telegram.py:113-130 and telegram.py:56-88
        import json
        from io import BytesIO
        from types import SimpleNamespace
        from django.test import override_settings
        from pytest import MonkeyPatch

        @contextmanager
        def telegram_reply(request, *, timeout):
            assert timeout == 5 and request.full_url.endswith("/botd07-test-token/sendMessage")
            assert json.loads(request.data) == {"chat_id": "100200300", "text": "Space Works test alert."}
            payload = BytesIO(b'{"ok":true,"result":{"message_id":1}}')
            yield SimpleNamespace(status=200, read=payload.read)

        with MonkeyPatch.context() as patch, override_settings(TELEGRAM_BOT_TOKEN="d07-test-token"):
            patch.setattr("apps.integrations.telegram.urllib_request.urlopen", telegram_reply)
            yield None
    else:
        yield None


def file_stage(world, actor, store, data):
    # 1290 sweep: stage actual PNG bytes under the calling staff member; backend/apps/admin_api/views_walk_in_files.py:42-46,63-67
    from apps.evidence.storage import staging_key
    from apps.makerspaces.application_files import create_upload, file_question
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.makerspaces.test_application_files_989 import SCHEMA

    question = file_question(SCHEMA, "doc")
    with boundary_tenant_write(world.space.pk):
        upload = create_upload(actor, world.space, question, size=len(data), content_type="image/png")
    file_key = upload["file_key"]
    store.objects[staging_key(f"application-files/{world.space.pk}/{file_key}")] = data
    return file_key


def file_command(case, world, store):
    # 1290 sweep: enable the real file question on the local membership form; backend/apps/makerspaces/views_application_files.py:58-70 and backend/apps/admin_api/views_walk_in_files.py:38-67
    from apps.makerspaces.membership_admission_settings import update_settings
    from tests.makerspaces.test_application_files_989 import SCHEMA, png

    update_settings(world.actor, world.space, {"join_mode": "approval", "application_schema": SCHEMA})
    contents = png()
    body = {"question_id": "doc", "size": len(contents), "content_type": "image/png"}
    if case == COMPLETE:
        body["file_key"] = file_stage(world, world.actor, store, contents)
    return body, contents


def channel_command(case, world):
    # 1290 sweep: use the configured channel and a local staff destination; backend/apps/integrations/notification_api_channels.py:37-60 and notification_api_delivery.py:72-95
    from django.utils import timezone
    from apps.integrations.models_cutover import NotificationCutover
    from apps.integrations.models_destinations import NotificationDestination
    from apps.integrations.models_endpoints import ChannelConfiguration

    channel = "telegram"
    row, _ = ChannelConfiguration.objects.update_or_create(
        makerspace=world.space, channel=channel,
        defaults={"provider": channel, "enabled": True, "room_enabled": True, "personal_enabled": False})
    if case == CHANNEL:
        return {"channel": channel}, None, row
    if case == CONFIGURE:
        return {"channel": channel}, {"room_enabled": False}, row
    room = NotificationDestination.objects.create(makerspace=world.space, channel=channel,
                                                  label="D07 staff room", telegram_chat_id="100200300")
    NotificationCutover.objects.filter(pk=1).update(route="canonical", sending_enabled=True, activated_at=timezone.now())
    return {}, {"channel": channel, "room_id": room.pk}, room


def adapter_command(case, world):
    # 1290 sweep: use an actual adapter device and binding, with a retained decision or a schema-valid LED pose; backend/apps/devices/adapter_access.py:97-116 and services_adapter_locate.py:95-99
    from hashlib import sha256
    from base64 import b64encode
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from apps.devices.models import AdapterAccessLog, AdapterBinding, AdapterProfile, Device

    key = Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    device = Device.objects.create(makerspace=world.space, kind=Device.Kind.ADAPTER, status=Device.Status.ACTIVE,
                                   name="D07 adapter", key_version=1, public_key=b64encode(key).decode(),
                                   key_fingerprint=sha256(key).hexdigest(), created_by=world.actor)
    capability = "locate.calibrate" if case == AIM else "access.authorize"
    AdapterProfile.objects.create(device=device, makerspace=world.space, adapter_kind="bridge",
                                  capabilities=[{"name": capability, "version": 1}])
    binding = AdapterBinding.objects.create(device=device, makerspace=world.space, target_type="space",
                                            target_id="d07-desk", capabilities=[capability], created_by=world.actor)
    if case == AIM:
        return {"pk": binding.pk}, {"pose": {"kind": "led_segment", "strip": 0, "start": 0, "count": 1}}, binding
    row = AdapterAccessLog.objects.create(device=device, makerspace=world.space, binding=binding,
                                         credential_type="card", allowed=False, reason="unknown_credential")
    return {"pk": device.pk}, None, row


def report_subject(case, world, store):
    # 1290 sweep: prove each preview reads a local inventory, loan, scan or evidence fact; backend/apps/operations/reports_ab_stock.py:85-119, reports_ab_loans.py:18-37 and reports_ab_activity.py:67-82
    if case == LENDING:
        from tests.census.adapters.d07_sweep_batch02_rows import return_command

        return_command(world, store)
        return world.objects["d07_return_loan"].items.get().product_id
    if case == SCANS:
        from apps.boxes.services_scans import record_scan

        qr = world.objects["boxes.QrCode"]
        record_scan(world.actor, qr, "inventory_check", module="scanner")
        return qr.target_type, qr.target_id
    if case == GENERIC:
        return world.objects["evidence.EvidencePhoto"].evidence_type
    return world.objects["inventory.InventoryProduct"].pk


def prepare_control(op, world, transport, store):
    from django.utils import timezone
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    bindings, body, witness = {}, None, None
    with boundary_tenant_write(world.space.pk):
        if case in FILES:
            body, witness = file_command(case, world, store)
        elif case == VOLUNTEER:
            # 1290 sweep: log hours for an active tenant member; backend/apps/admin_api/views_community_volunteer.py:60-69
            from tests.census.inv_lane_a_01_D07 import _other_member, assert_own_hours_refused

            assert_own_hours_refused(world)
            body = {"member_id": _other_member(world).pk, "minutes": 60, "worked_on": timezone.localdate().isoformat(),
                    "description": "D07 volunteer shift"}
        elif case == CASH:
            # 1290 sweep: transfer cash for the local collector who has record_payment; backend/apps/payments/views_collection_sheet.py:57-70 and cash_handover.py:24-33
            body = {"collector_id": world.actor.pk, "amount": "12.50", "currency": "usd", "note": "D07 collection"}
        elif case == GSTIN:
            # 1290 sweep: use a GSTIN with a valid state code and check character; backend/apps/payments/views_tax.py:94-105
            body = {"gstin": GST_NUMBER}
        elif case in {CHANNEL, CONFIGURE, PING}:
            bindings, body, witness = channel_command(case, world)
        elif case == EXPORT:
            # 1290 sweep: create the redacted job shown in the manager's list without dispatching an export; backend/apps/data_export/views.py:51-57 and services.py:37-59
            from apps.data_export.services import create_export_job

            witness = create_export_job(world.actor, world.space)
        elif case in {DECISIONS, AIM}:
            bindings, body, witness = adapter_command(case, world)
        elif case in REPORTS:
            witness = report_subject(case, world, store)
    if "<int:makerspace_id>" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    return prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor), witness


def for_actor(case, prepared, witness, actor, world, store):
    # 1290 sweep: completion checks the actor-bound staging key; backend/apps/makerspaces/application_files.py:127-163
    if case == COMPLETE:
        file_key = file_stage(world, actor, store, witness)
        return replace(prepared, body={**prepared.body, "file_key": file_key})
    # 1290 sweep: each authorized collector can record their own cash; backend/apps/payments/views_collection_sheet.py:59-69 and cash_handover.py:24-33
    if case == CASH:
        return replace(prepared, body={**prepared.body, "collector_id": actor.pk})
    return prepared


def assert_control(case, prepared, response, witness):
    if case not in CASES:
        return
    data = response.data
    # 1290 sweep: require the local subject or exact result alongside the schema witness; backend/apps/admin_api/views_community_volunteer.py:63-69 and views_walk_in_files.py:42-67
    if case == VOLUNTEER:
        assert (data["member"], data["minutes"], data["status"]) == (prepared.body["member_id"], 60, "approved")
    elif case == PRESIGN:
        assert (data["question_id"], data["expected_bytes"], data["content_type"]) == ("doc", len(witness), "image/png")
    elif case == COMPLETE:
        from hashlib import sha256

        assert data["sha256"] == sha256(witness).hexdigest()
    elif case == CASH:
        assert (data["collector_id"], str(data["amount"]), data["currency"].lower()) == (
            prepared.body["collector_id"], "12.50", "usd")
    elif case == GSTIN:
        assert (data["valid"], data["gstin"], data["state_code"]) == (True, GST_NUMBER, "27")
    elif case in {CHANNEL, CONFIGURE}:
        assert (data["channel"], data["room_enabled"]) == (witness.channel, case == CHANNEL)
    elif case == PING:
        assert (data["accepted"], data["provider_id"], data["error_code"]) == (True, "", "")
    elif case == EXPORT:
        assert str(witness.pk) in {str(row["id"]) for row in data}
    elif case == DECISIONS:
        assert [str(row["id"]) for row in data["results"]] == [str(witness.pk)]
    elif case == AIM:
        assert (data["command"], data["capability"], str(data["binding"])) == ("aim", "locate.calibrate", str(witness.pk))
    elif case == GENERIC:
        assert data["report_key"] == ANALYTICS_PREVIEW_KEY
        assert any(row["evidence_type"] == witness and row["created_count"] >= 1 for row in data["typed_rows"])
    elif case == SUMMARY:
        assert data["products"] >= 1 and data["assets"] >= 1
    elif case == DAMAGE:
        assert any(row["product_id"] == witness for row in data["typed_rows"])
    elif case == LENDING:
        assert any((row["product_id"], row["times_lent"], row["total_quantity_lent"]) == (witness, 1, 1)
                   for row in data["typed_rows"])
    elif case == SCANS:
        assert any((row["target_type"], row["target_id"], row["context"], row["count"])
                   == (*witness, "inventory_check", 1) for row in data["typed_rows"])
