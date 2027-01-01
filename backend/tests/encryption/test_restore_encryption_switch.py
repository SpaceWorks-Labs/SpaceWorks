"""A backup and the server it returns to can disagree about encryption. All combinations; no database."""
import json
import secrets
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.backup import space_restore_apply, space_restore_keys, space_restore_runner, space_restore_sealing
from apps.backup.space_restore_plan import SpaceArchive, SpaceRestoreError, file_name
from apps.core.makerspace_admission import require_servable
from apps.encryption import key_reopen, look_alikes
from apps.encryption.crypto import PiiKeyUnavailable, decrypt, encrypt, is_envelope
from apps.encryption.look_alikes import KeyHistory
from apps.encryption.registry import fields_for_label
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import blind_indexes, event_hashes, materialization, services_import_staging as staging
from apps.tenant_migration import tenant_dump_target_readiness as dump_target
from apps.tenant_migration.target_encryption import TargetEncryptionOff
from apps.tenant_migration.tenant_dump_errors import TenantDumpTargetError

REQUEST, REGISTRATION = "hardware_requests.HardwareRequest", "events.EventRegistration"
HISTORY, REVIEW = "events.EventAnswerDerivation", "payments.EventPayeeRevision"
DEK = secrets.token_bytes(32)
SPACE = SimpleNamespace(pk=5)
BROKEN = "pii:gcm:v1:1:hello"


def _sealed(label, pk, field, text="Ada Lovelace", version=1):
    model = apps.get_model(label)
    return encrypt(text.encode(), DEK, key_version=version, makerspace_id=5, table=model._meta.db_table,
                   pk=model._meta.pk.to_python(pk), field=field)


def _opened(label, pk, field, value):
    return decrypt(value, DEK, makerspace_id=5, table=apps.get_model(label)._meta.db_table, pk=pk, field=field).decode()


PLAIN = {"pk": 1, "fields": {"requester_name": "Ada Lovelace", "requester_contact_email": ""}}
SEALED = {"pk": 2, "fields": {"requester_name": _sealed(REQUEST, 2, "requester_name")}}


@pytest.fixture
def archive(tmp_path):
    def build(tables, versions=(1,)):
        (tmp_path / "tenant").mkdir()
        (tmp_path / "manifest.json").write_text(json.dumps({
            "scope": "makerspace", "makerspace_id": 5,
            "encryption_keys": {"encrypted": True, "versions": list(versions)}}), encoding="utf-8")
        for label, rows in tables.items():
            (tmp_path / "tenant" / file_name(label)).write_text(json.dumps(rows), encoding="utf-8")
        return SpaceArchive(tmp_path)
    return build


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    """Space 5 with version 1 in use; ``made`` counts how often the write key was asked for."""
    row = SimpleNamespace(version=1, status="active", makerspace_id=5, broker_backend="local", wrapped_dek=DEK)
    made = []
    monkeypatch.setattr(key_reopen, "MakerspaceEncryptionKey", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_kwargs: [row])))
    monkeypatch.setattr(key_reopen, "broker_for_backend", lambda _backend: SimpleNamespace(
        unwrap_dek=lambda wrapped, _space, _version: wrapped))
    monkeypatch.setattr(space_restore_keys, "returning_rows", lambda model, archive: archive.rows(model._meta.label))
    monkeypatch.setattr(space_restore_sealing.services, "get_or_create_active_dek",
                        lambda space: made.append(space) or SimpleNamespace(key=row, dek=DEK))
    monkeypatch.setattr(space_restore_sealing, "_has_key", lambda _space: True)
    monkeypatch.setattr(look_alikes, "key_history", lambda _space: KeyHistory(True, frozenset({1, 2})))
    return made


def _restored(monkeypatch, archive, label, spare=None):
    """What the restore would insert: the key check, then the real insert loop up to the SQL."""
    space_restore_keys.required_versions(SPACE, archive)
    written = []

    class Cursor:
        rowcount = 1
        execute = lambda self, *_args: None  # noqa: E731
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *_args: None  # noqa: E731

    monkeypatch.setattr(space_restore_apply, "returning_rows", lambda model, archive: archive.rows(model._meta.label))
    monkeypatch.setattr(space_restore_apply, "connection", SimpleNamespace(
        ops=SimpleNamespace(quote_name=str), cursor=Cursor))
    monkeypatch.setattr(space_restore_apply, "prepared_record",
                        lambda _model, record, _connection: written.append(record) or ((), ()))
    passing = SimpleNamespace(remap=lambda _model, record: record, admit=lambda _model, record: record,
                              strip=lambda _model, record: record)
    space_restore_apply._insert(apps.get_model(label), archive, passing, passing, passing,
                                space_restore_sealing.RowSealer(5, archive, spare))
    return [row["fields"] for row in written]


def test_plain_backup_on_a_server_that_encrypts_is_sealed(settings, monkeypatch, archive, keys):
    settings.PII_ENCRYPTION_ENABLED = True
    [fields] = _restored(monkeypatch, archive({REQUEST: [PLAIN]}), REQUEST)
    assert _opened(REQUEST, 1, "requester_name", fields["requester_name"]) == "Ada Lovelace"
    assert fields["requester_contact_email"] == "" and keys == [5]


def _closed_space(monkeypatch, *, archived, paused):
    """Space 5 has no key; the real admission rule answers a "write" lock. Returns the keys that were stored."""
    space = Makerspace(pk=5, archived_at=timezone.now() if archived else None,
                       lifecycle_state="suspended" if paused else "active")
    stored = []

    def lock(space_id, *, role, **_options):
        if role == "write":
            require_servable({5: space}, [space_id])
        return space

    monkeypatch.setattr(space_restore_sealing, "_has_key", lambda _space: bool(stored))
    monkeypatch.setattr(space_restore_sealing, "lock_makerspace", lock)
    monkeypatch.setattr(space_restore_sealing, "next_version", lambda _space, latest: latest + 1)
    monkeypatch.setattr(space_restore_sealing.services, "_latest_version", lambda _space: len(stored))
    monkeypatch.setattr(space_restore_sealing.services, "_audit", lambda *_args, **_more: None)
    monkeypatch.setattr(space_restore_sealing.services, "configured_broker", lambda: SimpleNamespace(
        backend="local", create_dek=lambda _space, _version: SimpleNamespace(
            dek=DEK, wrapped_dek=b"wrapped", broker_key_id="k")))
    monkeypatch.setattr(space_restore_sealing.MakerspaceEncryptionKey, "objects", SimpleNamespace(
        create=lambda **facts: stored.append(facts) or SimpleNamespace(version=facts["version"])))
    return lock, stored


@pytest.mark.parametrize("plain", [True, False], ids=["plain", "nothing-plain"])
@pytest.mark.parametrize("enabled", [True, False], ids=["on", "off"])
@pytest.mark.parametrize(("archived", "paused"), [(True, False), (False, True), (True, True)],
                         ids=["archived", "paused", "both"])
def test_an_archived_or_paused_space_gets_a_key_only_when_a_value_is_sealed(
        settings, monkeypatch, archive, archived, paused, enabled, plain):
    settings.PII_ENCRYPTION_ENABLED = enabled
    lock, stored = _closed_space(monkeypatch, archived=archived, paused=paused)
    with pytest.raises(NotFound):
        lock(5, role="write")
    spare = space_restore_sealing.spare_key(5)
    assert (spare is not None) is enabled and stored == []
    row = PLAIN if plain else {"pk": 1, "fields": {"requester_name": ""}}
    [fields] = _restored(monkeypatch, archive({REQUEST: [row]}), REQUEST, spare)
    assert [key["version"] for key in stored] == ([1] if enabled and plain else [])
    assert (fields == row["fields"]) is not (enabled and plain)


def test_a_key_service_that_does_not_answer_stops_only_a_restore_that_seals(settings, monkeypatch, archive):
    settings.PII_ENCRYPTION_ENABLED = True
    _lock, stored = _closed_space(monkeypatch, archived=True, paused=False)

    def silent():
        raise ImproperlyConfigured("no answer")

    monkeypatch.setattr(space_restore_sealing.services, "configured_broker", silent)
    assert space_restore_sealing.spare_key(5) is None
    model, sealer = apps.get_model(REQUEST), space_restore_sealing.RowSealer(5, archive({}))
    empty = {"pk": 1, "fields": {"requester_name": ""}}
    assert sealer.seal(model, empty, empty["fields"]) is empty
    with pytest.raises(PiiKeyUnavailable):
        sealer.seal(model, PLAIN, PLAIN["fields"])
    assert stored == []


def test_plain_backup_on_a_server_that_does_not_encrypt_stays_as_it_is(settings, monkeypatch, archive, keys):
    settings.PII_ENCRYPTION_ENABLED = False
    assert _restored(monkeypatch, archive({REQUEST: [PLAIN]}), REQUEST) == [PLAIN["fields"]] and keys == []


def test_sealed_backup_on_a_server_that_encrypts_returns_unchanged(settings, monkeypatch, archive, keys):
    settings.PII_ENCRYPTION_ENABLED = True
    assert _restored(monkeypatch, archive({REQUEST: [SEALED]}), REQUEST) == [SEALED["fields"]] and keys == []


@pytest.mark.parametrize("rows", [[SEALED], [PLAIN, SEALED]], ids=["sealed", "mixed"])
def test_sealed_values_are_refused_while_encryption_is_off(settings, archive, rows):
    settings.PII_ENCRYPTION_ENABLED = False
    with pytest.raises(SpaceRestoreError) as refused:
        space_restore_keys.required_versions(SPACE, archive({REQUEST: rows}))
    assert refused.value.code == "archive_encryption_off"
    assert "PII_ENCRYPTION_ENABLED" in str(refused.value) and str(refused.value).endswith("Nothing was changed.")


def test_a_mixed_backup_works_when_encryption_is_on(settings, monkeypatch, archive):
    settings.PII_ENCRYPTION_ENABLED = True
    first, second = _restored(monkeypatch, archive({REQUEST: [PLAIN, SEALED]}), REQUEST)
    assert is_envelope(first["requester_name"]) and second == SEALED["fields"]


def test_columns_that_every_server_seals_do_not_need_the_switch(settings, archive):
    settings.PII_ENCRYPTION_ENABLED = False
    [required, *_] = [item.field_name for item in fields_for_label(REVIEW) if item.encryption_required]
    birth = {"pk": 1, "fields": {"source_dob_envelope": _sealed(HISTORY, 1, "source_dob_envelope")}}
    payee = {"pk": 1, "fields": {required: _sealed(REVIEW, 1, required)}}
    assert space_restore_keys.required_versions(SPACE, archive({HISTORY: [birth], REVIEW: [payee]})) == {1}


def test_typed_text_that_looks_sealed_is_sealed_and_a_newer_live_value_is_not_sealed_twice(settings, archive):
    settings.PII_ENCRYPTION_ENABLED = True
    model, newer = apps.get_model(REQUEST), _sealed(REQUEST, 1, "requester_name", version=2)
    sealer = space_restore_sealing.RowSealer(5, archive({}))  # the backup knows version 1 only
    typed = {"requester_name": BROKEN}
    sealed = sealer.seal(model, {"pk": 1, "fields": typed}, typed)["fields"]["requester_name"]
    assert _opened(REQUEST, 1, "requester_name", sealed) == BROKEN
    for archived in (None, {"requester_name": "Ada Lovelace"}):  # a live row put back, a live value kept
        record = {"pk": 1, "fields": {"requester_name": newer}}
        assert sealer.seal(model, record, archived) is record


def test_a_sealed_registration_is_still_found_by_its_address(settings, monkeypatch, archive):
    settings.PII_ENCRYPTION_ENABLED = True
    settings.PII_SEARCH_HASH_KEY = "A" * 43 + "="
    monkeypatch.setattr(event_hashes, "active_generation", lambda: SimpleNamespace(generation=3))
    row = {"pk": 9, "fields": {"event": 4, "email": "Ada@example.test", "email_exact_hash": None,
                               "email_hash_generation": None}}
    [fields] = _restored(monkeypatch, archive({REGISTRATION: [row]}), REGISTRATION)
    assert _opened(REGISTRATION, 9, "email", fields["email"]) == "Ada@example.test"
    assert fields["email_exact_hash"] == event_hashes.event_email_hash(
        "ada@example.test", generation=3, makerspace_id=5, event_id=4)
    assert fields["email_hash_generation"] == 3


def _index(monkeypatch, values):
    field = next(item for item in fields_for_label(REQUEST) if item.field_name == "requester_name")
    rows = []
    for pk, value in enumerate(values, 1):
        row = apps.get_model(REQUEST)()
        row._state.adding, row.pk = False, pk
        row.__dict__["requester_name"] = value
        rows.append(row)
    query = SimpleNamespace(iterator=lambda **_kwargs: iter(rows))
    query.filter = query.only = lambda *_args, **_kwargs: query
    texts, stored = [], []
    monkeypatch.setattr(blind_indexes, "all_fields", lambda: [field])
    monkeypatch.setattr(blind_indexes, "every_row", lambda _model: query)
    monkeypatch.setattr(blind_indexes, "active_generation", lambda: SimpleNamespace(generation=1))
    monkeypatch.setattr(blind_indexes, "write_key", lambda _space: (1, DEK))
    monkeypatch.setattr(blind_indexes, "bloom_bits", lambda text, **_kwargs: texts.append(text))
    monkeypatch.setattr(blind_indexes.services, "get_dek", lambda _space, _version: DEK)
    monkeypatch.setattr(look_alikes, "makerspace_id_for", lambda _row, _field: 5)
    created = SimpleNamespace(bulk_create=lambda batch: stored.extend(batch))
    index = lambda **facts: facts  # noqa: E731
    index.objects = created
    monkeypatch.setattr(blind_indexes, "PiiBlindIndex", index)
    return blind_indexes.rebuild_blind_indexes(SPACE), texts


def test_the_search_index_reads_plain_text_as_text(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = True
    sealed = _sealed(REQUEST, 2, "requester_name", "Grace Hopper")
    assert _index(monkeypatch, ["Ada Lovelace", sealed, ""]) == (2, ["Ada Lovelace", "Grace Hopper"])


def test_no_search_index_is_built_while_encryption_is_off(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    assert _index(monkeypatch, ["Ada Lovelace"]) == (0, [])


def test_the_failure_names_its_cause_and_never_a_value():
    keys_gone = space_restore_runner._typed(PiiKeyUnavailable())
    assert keys_gone.code == "encryption_unavailable" and "PII_MASTER_KEY" in str(keys_gone)
    unknown = space_restore_runner._typed(LookupError("Ada Lovelace"))
    assert unknown.code == "restore_failed" and "LookupError" in str(unknown) and "Ada" not in str(unknown)
    assert all(str(error).endswith("Nothing was changed.") for error in (keys_gone, unknown))


def test_a_moved_space_is_refused_before_anything_is_written(settings, monkeypatch, tmp_path):
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(materialization, "prepare_import_objects", lambda *_args: pytest.fail("the import went on"))
    monkeypatch.setattr(materialization, "handle_materialization_failure", lambda **_facts: None)
    with pytest.raises(TargetEncryptionOff, match="Switch it on"):
        materialization.materialize_tenant(tmp_path, SimpleNamespace(pk="job"), ())


def test_reading_a_moved_space_stops_before_the_file_is_opened(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    job, failed = SimpleNamespace(archive_path="x", source_archive_digest="d"), []
    rows = SimpleNamespace(filter=lambda **_kwargs: SimpleNamespace(first=lambda: job))
    monkeypatch.setattr(staging, "TenantImportJob", SimpleNamespace(objects=rows))
    monkeypatch.setattr(staging, "User", SimpleNamespace(objects=rows))
    monkeypatch.setattr("apps.operations.cloud_jobs.admission.admit_import", lambda _job: True)
    monkeypatch.setattr("apps.backup.managed.staging.is_locator", lambda _path: False)
    monkeypatch.setattr(staging, "_claim_staging_lease", lambda _job: ("token", job))
    monkeypatch.setattr(staging, "_require_superadmin", lambda _actor: None)
    monkeypatch.setattr(staging, "sha256_file", lambda _path: "d")
    monkeypatch.setattr(staging, "decrypted_archive", lambda _path: pytest.fail("the file was opened"))
    monkeypatch.setattr(staging, "_persist_staging_failure", lambda *args: failed.append(args[3]))
    staging.stage_import_job("job", actor_id=1)
    assert [error.code for error in failed] == ["encryption_off"]


def test_a_tenant_dump_with_sealed_values_is_refused_too(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(dump_target, "_importing_target", lambda _space: SPACE)
    with pytest.raises(TenantDumpTargetError) as refused:
        dump_target.create_target_search_generation.__wrapped__(5)
    assert refused.value.code == "encryption_off"
