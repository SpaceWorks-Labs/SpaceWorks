import logging
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db.models.signals import post_init
from requests import Response

from apps.audit import batch_scheduler, batches, control_log, signing
from apps.audit.anchors import AnchorConfigurationError, AnchorConflict, AnchorInvalidEvidence
from apps.audit.anchors_http import HttpCollectorAnchorSink
from apps.audit.models import AuditLog
from apps.audit.presentation import project_meta
from apps.audit.presentation_catalog import PRESENTATION_CATALOG
from apps.audit.services import record
from apps.makerspaces.models import Makerspace
from tests.audit_batch_helpers import MemoryAnchorSink


@pytest.fixture
def http_config(settings):
    settings.AUDIT_ATTESTATION_HTTP_URL = "https://collector.example.test"
    settings.AUDIT_ATTESTATION_HTTP_BEARER_TOKEN = "test-token"


@pytest.mark.parametrize("operation,raw,error", [
    ("fetch_rotation", b'{"payload":"x"}', AnchorConflict),
    ("fetch", b'{"payload":{"deployment_id":"d","scope":"global","signer_fingerprint":"s","batch_seq":Infinity}}',
     AnchorInvalidEvidence),
    ("fetch_scope_head", b'{"batch_seq":Infinity}', AnchorConflict),
])
def test_collector_wrong_shape_is_invalid_evidence(http_config, monkeypatch, operation, raw, error):
    response = Response()
    response.status_code = 200
    response._content = raw
    sink = HttpCollectorAnchorSink()
    monkeypatch.setattr(sink, "_get", lambda *args: response)
    args = {
        "fetch_rotation": (("d", "global", "old", "new", 0),),
        "fetch": (("d", "global", "s", 1),),
        "fetch_scope_head": ("d", "global"),
    }
    with pytest.raises(error) as failure:
        getattr(sink, operation)(*args[operation])
    assert type(failure.value) is error


@pytest.mark.parametrize("timeout", [0, -1, "nan", "inf"])
def test_collector_rejects_invalid_timeout_before_io(http_config, settings, timeout):
    settings.AUDIT_ATTESTATION_HTTP_TIMEOUT = timeout
    with pytest.raises(AnchorConfigurationError, match=r"^The audit collector timeout is invalid\.$"):
        HttpCollectorAnchorSink()


@pytest.fixture
def signing_scope(settings):
    settings.AUDIT_ATTESTATION_DEPLOYMENT_ID = "line-platform-01"
    space = Makerspace.objects.create(name="Platform audit", slug="line-platform-01-audit")
    sink = MemoryAnchorSink()
    return space, sink, batches.activate_scope(space.pk, sink)


@pytest.mark.django_db(transaction=True)
def test_seal_scope_takes_one_ordered_slice_and_leaves_the_rest(signing_scope, monkeypatch):
    space, _, key = signing_scope
    initial = batches.seal_scope(space.pk, key)
    monkeypatch.setattr(batches, "MAX_BATCH_ROWS", 2, raising=False)
    ids = [record(None, "test.audit_batch_limit", makerspace=space).pk for _ in range(3)]
    first = batches.seal_scope(space.pk, key)
    second = batches.seal_scope(space.pk, key)
    assert first.leaf_count == 2 and second.leaf_count == 1
    assert first.batch_seq == (initial.batch_seq + 1 if initial else 1)
    assert bytes(second.prev_batch_root) == bytes(first.merkle_root)
    assert list(first.leaves.order_by("leaf_position").values_list("audit_log_id", flat=True)) == ids[:2]
    assert list(second.leaves.values_list("audit_log_id", flat=True)) == ids[2:]
    assert batches.seal_scope(space.pk, key) is None


@pytest.mark.django_db(transaction=True)
def test_synchronization_reads_only_activation_and_head_when_caught_up(signing_scope, monkeypatch):
    space, sink, key = signing_scope
    for _ in range(12):
        record(None, "test.audit_caught_up", makerspace=space)
        sink.publish(batches.batch_envelope(batches.seal_scope(space.pk, key)))
    fetch = Mock(wraps=sink.fetch)
    head = Mock(wraps=sink.fetch_scope_head)
    monkeypatch.setattr(sink, "fetch", fetch)
    monkeypatch.setattr(sink, "fetch_scope_head", head)
    batches.synchronize_anchors(space.pk, sink, key)
    assert head.call_count == 1
    assert [call.args[0][-1] for call in fetch.call_args_list] == [0, 12]


@pytest.mark.parametrize("error,event,level,failed", [
    (AnchorConflict("conflict"), "audit_attestation_scope_failed", logging.ERROR, 1),
    (batches.AuditSigningKeyRotationPending("pending"), "audit_attestation_rotation_pending", logging.INFO, 0),
])
def test_scheduler_reports_anchor_conflict_and_rotation_pause(
    settings, monkeypatch, caplog, error, event, level, failed,
):
    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "http"
    monkeypatch.setattr(batch_scheduler, "is_writable_primary", lambda: True)
    monkeypatch.setattr(batch_scheduler, "_scope_keys", lambda: [SimpleNamespace(makerspace_id=5)])
    monkeypatch.setattr(batch_scheduler, "configured_sink", object)
    monkeypatch.setattr(batches, "scope_session_lock", lambda _: nullcontext())
    monkeypatch.setattr(batches, "activate_scope", Mock())
    monkeypatch.setattr(batches, "synchronize_anchors", Mock())
    monkeypatch.setattr(batches, "seal_scope", Mock(side_effect=error))
    with caplog.at_level(logging.INFO):
        assert batch_scheduler.run_audit_attestation() == {"sealed": 0, "failed": failed}
    entry, = [item for item in caplog.records if item.msg == event]
    assert entry.levelno == level and entry.makerspace_id == 5
    if failed:
        assert entry.error_class == "AnchorConflict"
        assert entry.exc_info[1] is error


def test_scheduler_publishes_a_bounded_number_of_batches_per_scope(settings, monkeypatch):
    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "http"
    sink = Mock()
    monkeypatch.setattr(batch_scheduler, "configured_sink", lambda: sink)
    monkeypatch.setattr(batch_scheduler, "is_writable_primary", lambda: True)
    monkeypatch.setattr(batch_scheduler, "_scope_keys", lambda: [SimpleNamespace(makerspace_id=5)])
    monkeypatch.setattr(batch_scheduler, "MAX_BATCHES_PER_SCOPE", 2, raising=False)
    monkeypatch.setattr(batches, "scope_session_lock", lambda _: nullcontext())
    monkeypatch.setattr(batches, "activate_scope", Mock())
    monkeypatch.setattr(batches, "synchronize_anchors", Mock())
    seal = Mock(side_effect=["first", "second", "third"])
    monkeypatch.setattr(batches, "seal_scope", seal)
    monkeypatch.setattr(batches, "batch_envelope", lambda batch: batch)
    assert batch_scheduler.run_audit_attestation() == {"sealed": 2, "failed": 0}
    assert [call.args[0] for call in sink.publish.call_args_list] == ["first", "second"]
    assert seal.call_count == 2


@pytest.mark.django_db(transaction=True)
def test_genesis_validation_hydrates_only_manifest_rows(signing_scope):
    space, _, key = signing_scope
    for _ in range(50):
        record(None, "test.after_genesis", makerspace=space)
    seen = []

    def loaded(sender, instance, **kwargs):
        seen.append(instance.pk)

    post_init.connect(loaded, sender=AuditLog)
    try:
        signing.validate_genesis_database(key)
    finally:
        post_init.disconnect(loaded, sender=AuditLog)
    assert sorted(seen) == sorted(entry["audit_log_id"] for entry in key.activation_payload["genesis_rows"])


@pytest.mark.django_db  # the wrapped action is one transaction (the delete and its audit row)
@pytest.mark.parametrize("count,ids", [(3, [1, 2, 3]), (201, list(range(1, 201)))])
def test_bulk_delete_audit_captures_a_bounded_pk_list_before_deletion(monkeypatch, count, ids):
    modeladmin = SimpleNamespace(model=SimpleNamespace(_meta=SimpleNamespace(label_lower="inventory.category")))
    request = SimpleNamespace(user=object(), POST={"post": "yes"})
    rows = Mock()
    rows.count.return_value = count
    rows.order_by.return_value.values_list.return_value = ids
    audit = Mock()
    monkeypatch.setattr(control_log.audit, "record", audit)

    def delete(*args):
        ids.clear()

    expected = [str(pk) for pk in ids]
    control_log._audited(delete)(modeladmin, request, rows)
    audit.assert_called_once_with(
        request.user, "control.objects_deleted", target_type="inventory.category",
        meta={"via": "control", "model": "inventory.category", "count": count, "object_ids": expected,
              "ids_truncated": count > len(expected)},
    )
    assert project_meta("control.objects_deleted", audit.call_args.kwargs["meta"])[0]["object_ids"] == expected


def test_staff_card_revocation_hides_legacy_free_text():
    assert project_meta("staff_card.revoked", {"card_id": 7, "reason": "Priya on sick leave"}) == (
        {"card_id": 7}, True,
    )


@pytest.mark.parametrize("action,private_keys", [
    ("tenant_migration.source_quiesced", ("owner_id", "fencing_token")),
    ("tenant_migration.tenant_dump_captured", ("gate_owner_id", "gate_fencing_token")),
])
def test_source_gate_lease_coordinates_are_withheld(action, private_keys):
    assert project_meta(action, dict.fromkeys(private_keys, "internal")) == ({}, True)


def test_free_text_like_audit_leaves_remain_explicitly_reviewed():
    terms = {"reason", "note", "notes", "name", "email", "phone", "message", "text",
             "body", "comment", "description", "label", "question"}
    reviewed = {
        ("report_schedule.paused", "reason"): "report_schedule_holders.tell_managers: creator_not_space_staff or creator_lacks_action",
        ("evidence.file_unusable", "reason"): "receipt_recovery._refusal: the server's own check of the file, no person's text",
        ("managed_hosting.hosting_type_changed", "reason"): "hosting transitions: superadmin or hosting_request",
        ("member_card.auto_issue_skipped", "reason"): "member_card_services: eligibility and quota codes",
        ("member_card.reissued", "reason"): "member_card_services: reissue codes",
        ("staff_card.auto_issue_skipped", "reason"): "staff_card_services: eligibility and quota codes",
        ("staff_card.reissued", "reason"): "staff_card_services and staff_card_hooks: manual or roles_changed",
        ("membership.renewal_held", "reason"): "membership_renewal_conditions: approval, reask or details",
        ("stocktake.schedule_skipped", "reason"): "stocktake scheduler: prior dispatch failure or quota code",
        ("membership.application_file_uploaded", "question"): "application_files: question key",
        ("membership.application_file_attached", "question"): "application_files_attach: question key",
        ("membership.application_file_removed", "question"): "application_files_erase: question key",
        ("membership.application_file_removed", "reason"): "application_files_erase: replacement, erasure, account purge, abandonment or retention",
        ("membership.application_file_viewed", "question"): "views_member_request_files: question key",
        ("presence.anthias_player_added", "name"): "views_anthias: device display name",
        ("presence.anthias_player_removed", "name"): "views_anthias: device display name",
        ("platform.pii_access_opened", "reason"): "Owner decision #111 Q12: justification for the space's managers",
        ("makerspace.security_setting_locked", "note"): "Existing platform lock note in security_settings.set_lock",
        ("settings.lock_created", "note"): "Existing delegation lock note in settings_authority_writes",
    }
    actual = {
        (action, path) for action, entry in PRESENTATION_CATALOG.items()
        for path in entry.permitted_meta_paths if path.rsplit(".", 1)[-1] in terms
    }
    assert actual == reviewed.keys()
