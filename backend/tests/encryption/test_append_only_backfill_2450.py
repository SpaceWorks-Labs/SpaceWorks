"""Decision 2450: old records that nothing may change can still be encrypted, and only that.

Needs PostgreSQL 16: the refusals under test are database triggers.
"""
import importlib
import json
import re

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction

from apps.encryption.append_only import APPEND_ONLY_LABELS, ONE_WAY_LABELS, ROW_SETTING, one_way_records
from apps.encryption.crypto import is_envelope
from apps.encryption.maintenance_programme import IMMUTABLE_LABELS
from apps.encryption.models import PiiBlindIndex
from apps.encryption.registry import fields_for_label, makerspace_id_for, registered_labels
from apps.encryption.write_fence import close_global, reopen
from apps.tenant_migration import preflight
from tests.encryption import leak_sweep_programme as programme, leak_sweep_release2 as release2
from tests.encryption.conftest import enabled_encryption
from tests.encryption.test_append_only_walk_2450 import FENCED_LABELS
from tests.encryption.test_leak_sweep import _objects

pytestmark = pytest.mark.django_db(transaction=True)

USAGE = {"requester_name": "Ada Example", "contact_email": "ada@example.test", "contact_phone": "+4912345",
         "note": "Ä" * 255}  # the longest note the forms take; encrypted it needs over 700 characters
# One column of each record that the encryption must never be able to change.
OTHER_COLUMN = {"machines.MachineUsageEntry": ("hours", "9"),
                "events.EventFeedbackResponse": ("created_at", "2026-01-01T00:00:00Z"),
                "events.EventBroadcast": ("design", "bold"),
                "events.EventAttendanceCertificate": ("event_title", "Another event")}
CRAFTED = "pii:gcm:v1:1:AAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAAAAAAAA"


def _row(label):
    if label == "events.AdmissionStageReview":
        return release2.create_event(label, "notes", "A careful applicant", programme.world())
    base = _objects()[label]
    if label == "events.EventBroadcast":  # a message made with the composer, confirmed and sent
        sent = type(base).objects.create(event=base.event, makerspace=base.makerspace, created_by=base.created_by,
                                         subject="Doors open", body="See you at nine", statuses=["confirmed"],
                                         render_schema_version=2)
        sent.confirmed_preview = sent.previews.create(
            created_by=base.created_by, content_sha256="a" * 64, revision="a" * 64, recipient_count=1)
        sent.status = "sent"
        sent.save()
        return sent
    if label == "machines.MachineUsageEntry":
        return type(base).objects.create(machine=base.machine, logged_by=base.logged_by, hours=1, **USAGE)
    if label == "bookings.BookingDepartureEvent":
        return type(base).objects.create(makerspace=base.makerspace, booking=base.booking, actor=base.actor,
                                         outcome="issue", source="member", remark="The vice is loose")
    return base


def _space(row):
    return makerspace_id_for(row, fields_for_label(row._meta.label)[0])


def _stored(row):
    with connection.cursor() as cursor:
        cursor.execute(f'SELECT to_jsonb(t) FROM "{row._meta.db_table}" t WHERE id = %s', [row.pk])
        value = cursor.fetchone()[0]
    return json.loads(value) if isinstance(value, str) else value


def _backfill(row, **options):
    call_command("backfill_scoped_pii", makerspace=_space(row), model=row._meta.label, **options)


def _update(row, values, named=None):
    """Write past the model, as the backfill does, with ``named`` in the setting."""
    with transaction.atomic(), connection.cursor() as cursor:
        if named is not None:
            cursor.execute("SELECT set_config(%s, %s, true)", [ROW_SETTING, named])
        sets = ", ".join(f'"{name}" = %s' for name in values)
        cursor.execute(f'UPDATE "{row._meta.db_table}" SET {sets} WHERE id = %s', [*values.values(), row.pk])


@pytest.mark.parametrize("label", sorted(APPEND_ONLY_LABELS))
def test_old_records_are_encrypted_readable_and_the_space_can_move(label, monkeypatch, capsys):
    row = _row(label)
    names = [field.field_name for field in fields_for_label(label)]
    before = _stored(row)
    filled = [name for name in names if before[name]]
    assert filled and not any(is_envelope(before[name]) for name in names)
    # The command counts the whole space, and for broadcasts the world already holds a draft.
    in_space = [_stored(each) for each in type(row)._base_manager.all() if _space(each) == _space(row)]
    plain = sum(bool(stored[name]) for stored in in_space for name in names)
    monkeypatch.setattr(preflight, "all_fields", lambda: fields_for_label(label))
    space = apps.get_model("makerspaces.Makerspace").objects.get(pk=_space(row))
    with enabled_encryption():
        _backfill(row, verify_only=True)
        assert f"plaintext={plain} " in capsys.readouterr().out.splitlines()[-1]
        with pytest.raises(preflight.SourcePreflightError, match="backfill_scoped_pii"):
            preflight._check_live_envelopes(space, [])

        _backfill(row)
        after = _stored(row)
        assert all(is_envelope(after[name]) for name in filled)
        assert {k: v for k, v in after.items() if k not in names} == {k: v for k, v in before.items() if k not in names}
        fresh = type(row)._base_manager.get(pk=row.pk)
        assert {name: getattr(fresh, name) for name in filled} == {name: before[name] for name in filled}

        capsys.readouterr()
        _backfill(row, verify_only=True)
        assert capsys.readouterr().out.splitlines()[-1].startswith("plaintext=0 ")
        preflight._check_live_envelopes(space, [])
        _backfill(row)
        assert _stored(row) == after  # a second run changes nothing
        indexed = {field.field_name for field in fields_for_label(label)
                   if field.index_kind in {"bloom", "bloom_exact"} and before[field.field_name]}
        assert set(PiiBlindIndex.objects.filter(model_label=label, object_id=row.pk)
                   .values_list("field_name", flat=True)) == indexed


@pytest.mark.parametrize("label", sorted(OTHER_COLUMN))
def test_the_permission_covers_one_row_its_protected_text_and_one_direction(label):
    row = _row(label)
    field = fields_for_label(label)[0].field_name
    here, other = f"{row._meta.db_table}:{row.pk}", dict([OTHER_COLUMN[label]])
    before = _stored(row)
    refused = [
        ({field: CRAFTED}, None), ({field: CRAFTED}, ""), ({field: CRAFTED}, f"{row._meta.db_table}:{row.pk + 1}"),
        ({field: CRAFTED}, f"other_table:{row.pk}"), (other, None), (other, here), ({field: CRAFTED, **other}, here),
        ({field: "new words"}, here), ({field: ""}, here), ({field: "pii:gcm:v1:1:short"}, here),
    ]
    for values, named in refused:
        with pytest.raises(DatabaseError):
            _update(row, values, named)
        assert _stored(row) == before, (values, named)
    with enabled_encryption():
        _backfill(row)
    sealed = _stored(row)
    for value in (before[field], CRAFTED):  # never back to text, never to another value
        with pytest.raises(DatabaseError):
            _update(row, {field: value}, here)
    assert _stored(row) == sealed


def test_the_models_still_refuse_every_later_save():
    with enabled_encryption():
        row = _row("machines.MachineUsageEntry")
        assert _stored(row)["note"].startswith("pii:gcm:v1:")  # a long note is stored at once as well
        with pytest.raises(Exception):
            row.save()


def test_a_stopped_run_keeps_what_it_did_and_the_next_one_finishes(monkeypatch):
    from apps.encryption.management.commands import backfill_scoped_pii as command
    first = _row("machines.MachineUsageEntry")
    rows = [first] + [type(first).objects.create(machine=first.machine, hours=1, **USAGE) for _ in range(2)]
    real, calls = command.encrypt_append_only, []

    def stops(row, history):
        calls.append(row.pk)
        if len(calls) == 2:
            real(row, history)
            raise KeyboardInterrupt
        return real(row, history)

    with enabled_encryption():
        with monkeypatch.context() as patch:
            patch.setattr(command, "encrypt_append_only", stops)
            with pytest.raises(KeyboardInterrupt):
                _backfill(first, batch_size=1, resume_after_pk=first.pk - 1)
        assert [is_envelope(_stored(row)["note"]) for row in rows] == [True, False, False]
        _backfill(first, batch_size=1, resume_after_pk=first.pk)
        assert all(is_envelope(_stored(row)["note"]) for row in rows)


@pytest.mark.parametrize("fault", ["another text", "another row"])
def test_a_value_that_would_not_open_to_the_same_text_is_never_written(fault, monkeypatch):
    from apps.encryption import append_only
    row = _row("machines.MachineUsageEntry")
    before, real = _stored(row), append_only.encrypt

    def wrong(plaintext, key, **scope):  # a value of the right form, as the trigger would accept it
        if scope["field"] == "note":
            return real(b"something else", key, **scope) if fault == "another text" else real(
                plaintext, key, **{**scope, "pk": scope["pk"] + 1})
        return real(plaintext, key, **scope)

    with enabled_encryption():
        with monkeypatch.context() as patch:
            patch.setattr(append_only, "encrypt", wrong)
            with pytest.raises(CommandError, match=rf"MachineUsageEntry id {row.pk}: the encrypted note does not open"):
                _backfill(row)
        assert _stored(row) == before
        assert not PiiBlindIndex.objects.filter(model_label=row._meta.label, object_id=row.pk).exists()
        _backfill(row)
        assert is_envelope(_stored(row)["note"])


def test_the_migrations_run_twice_and_back_and_never_cut_an_encrypted_note():
    def sql(app, name, way):
        operations = importlib.import_module(f"apps.{app}.migrations.{name}").Migration.operations
        operation = operations[0]
        operation = getattr(operation, "database_operations", [operation])[0]
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(getattr(operation, way))

    steps = [("encryption", "0013_append_only_backfill"), ("machines", "0051_usage_entry_backfill"),
             ("machines", "0052_usage_note_text"), ("events", "0116_append_only_backfill")]
    row = _row("machines.MachineUsageEntry")
    for app, name in reversed(steps):
        sql(app, name, "reverse_sql")
    with pytest.raises(DatabaseError):
        _update(row, {"note": CRAFTED}, f"{row._meta.db_table}:{row.pk}")  # as strict as before this change
    for _ in range(2):
        for app, name in steps:
            sql(app, name, "sql")
    with enabled_encryption():
        _backfill(row)
        sealed = _stored(row)["note"]
        assert len(sealed) > 255
        with pytest.raises(DatabaseError):
            sql("machines", "0052_usage_note_text", "reverse_sql")
        assert _stored(row)["note"] == sealed


@pytest.mark.parametrize("label", sorted(APPEND_ONLY_LABELS))
def test_the_way_back_refuses_before_the_first_change_and_names_what_stays_encrypted(label, capsys):
    from django.contrib.auth import get_user_model
    from apps.hardware_requests.models import HardwareRequest
    from apps.makerspaces.models import Makerspace
    operator = get_user_model().objects.create_superuser(username="rollback-operator-2450")
    row = _row(label)  # in another space than the one that is decrypted
    space = Makerspace.objects.create(name="Way back", slug="way-back-2450")
    request = HardwareRequest.objects.create(
        makerspace=space, requester=operator, requester_username="way-back", requester_name="Ada Example",
        requester_contact_email="ada@example.test", requester_contact_phone="1")

    def decrypt(target, **options):
        call_command("decrypt_scoped_pii", makerspace=_space(target), model=target._meta.label,
                     actor_id=operator.pk, **options)

    with enabled_encryption():
        _backfill(request)
        _backfill(row)
        sealed = _stored(request)
        operation = close_global("decrypt_rollback", operator.pk, all_makerspaces=True)
        try:
            if label in ONE_WAY_LABELS:
                assert one_way_records() == {label: 1}
                decrypt(request, dry_run=True)
                assert f"{label} (1)" in capsys.readouterr().err
                with pytest.raises(CommandError, match=rf"{label} \(1\)\. Nothing was changed"):
                    decrypt(request, confirm_makerspace=space.pk, fence_operation=str(operation))
                assert _stored(request) == sealed
            else:
                assert one_way_records() == {}
                for target in (request, row):
                    decrypt(target, confirm_makerspace=_space(target), fence_operation=str(operation))
                    first = fields_for_label(target._meta.label)[0].field_name
                    assert not is_envelope(_stored(target)[first])
        finally:
            reopen(operation, operator.pk)


def test_it_also_runs_while_the_write_fence_is_closed_for_switching_on():
    from django.contrib.auth import get_user_model
    row = _row("machines.MachineUsageEntry")
    operator = get_user_model().objects.create_superuser(username="fence-operator-2450")
    with enabled_encryption():
        operation = close_global("enable_transition", operator.pk, all_makerspaces=True)
        try:
            with pytest.raises(Exception):
                _backfill(row)
            assert not is_envelope(_stored(row)["note"])
            _backfill(row, fence_operation=operation)
            assert is_envelope(_stored(row)["note"])
        finally:
            reopen(operation, operator.pk)


def test_typed_text_in_the_form_of_an_encrypted_value_is_named_and_kept():
    row = _row("machines.MachineUsageEntry")
    table = row._meta.db_table
    with connection.cursor() as cursor:  # such a row can only be from before the rule that refuses it
        cursor.execute(f'ALTER TABLE "{table}" DISABLE TRIGGER machine_usage_entry_no_update')
        cursor.execute(f'UPDATE "{table}" SET requester_name = %s WHERE id = %s', [CRAFTED, row.pk])
        cursor.execute(f'ALTER TABLE "{table}" ENABLE TRIGGER machine_usage_entry_no_update')
    with enabled_encryption():
        with pytest.raises(CommandError, match=rf"MachineUsageEntry id {row.pk}$"):
            _backfill(row)
    assert _stored(row)["requester_name"] == CRAFTED


def test_no_other_trigger_refuses_the_encryption_of_protected_text():
    """The walk over the live database: every update trigger on a table with protected text."""
    unknown = []
    with connection.cursor() as cursor:
        for label in sorted(set(registered_labels()) - IMMUTABLE_LABELS - FENCED_LABELS):
            fields = fields_for_label(label)
            if any(field.encryption_required for field in fields):
                continue
            model = apps.get_model(label)
            cursor.execute(
                "SELECT p.proname, p.prosrc FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid "
                "WHERE t.tgrelid = %s::regclass AND NOT t.tgisinternal AND (t.tgtype & 16) <> 0 "
                # A trigger for named columns only matters when one of them is protected text.
                "AND (cardinality(t.tgattr::int2[]) = 0 OR EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = t.tgrelid "
                "AND a.attnum = ANY (t.tgattr::int2[]) AND a.attname = ANY (%s)))",
                [model._meta.db_table, [model._meta.get_field(field.field_name).column for field in fields]])
            for name, source in cursor.fetchall():
                columns = "|".join(model._meta.get_field(field.field_name).column for field in fields)
                refuses = re.search(rf"\b(NEW|OLD)\.({columns})\b", source) or "to_jsonb" in source or not re.search(
                    r"\bIF\b", source)
                knows = "pii_backfill_row_allowed" in source or "pii:gcm" in source
                if "RAISE" in source and refuses and not knows:
                    unknown.append((label, name))
    assert not unknown, "These triggers would stop backfill_scoped_pii: look at each one."
