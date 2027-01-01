"""Rows of closed rounds, reported jobs and expired files survive a one-space restore (B16 F1).

Needs PostgreSQL 16: the guards are triggers.
"""
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.backup.space_restore_apply import apply_space_restore
from apps.backup.space_restore_guards import SETTING
from apps.backup.space_restore_plan import KEPT_LIVE, restorable_labels
from apps.core.lock_order import lock_makerspace
from apps.tenant_migration.dependency_order import topologically_sort_models
from tests.backup.restore_insert_guards import READS_A_LATER_TABLE, decided
from tests.backup.space_restore_helpers import build_space_archive, fingerprint
from tests.events.pairwise_helpers import judge_command, pairwise_round, pairwise_world

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _rows_only(monkeypatch):
    """These tests are about rows; stored files have their own round trip in the spike test."""
    monkeypatch.setattr("tests.backup.space_restore_helpers.capture_objects", lambda *args, **kwargs: [])


def _model(name):
    return apps.get_model("events", name)


def _round_trip(space, tmp_path):
    before = fingerprint(space.pk)
    archive = build_space_archive(space, tmp_path / "archive")
    with transaction.atomic():
        report = apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting(%s, true)", [SETTING])
            assert not cursor.fetchone()[0]  # cleared as soon as the last row is in
    assert fingerprint(space.pk) == before
    return report


def test_walk_every_insert_guard_on_a_restorable_table_is_decided():
    tables = [apps.get_model(label)._meta.db_table for label in (*restorable_labels(), *KEPT_LIVE)]
    with connection.cursor() as cursor:
        # tgtype bits: 1 = row, 2 = before, 4 = insert. A constraint trigger is never BEFORE.
        cursor.execute(
            "SELECT DISTINCT p.proname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_proc p ON p.oid = t.tgfoid WHERE NOT t.tgisinternal AND c.relname = ANY(%s) "
            "AND t.tgtype & 2 = 2 AND t.tgtype & 4 = 4", [tables])
        functions = {row[0] for row in cursor.fetchall()}
    assert functions, "the guards must be installed for this test to mean anything"
    undecided = sorted(name for name in functions if not decided(name))
    assert not undecided, f"decide in restore_insert_guards.py how a restore passes: {undecided}"


def test_walk_no_insert_guard_reads_a_table_restored_after_its_own():
    models = topologically_sort_models(
        [apps.get_model(label) for label in (*restorable_labels(), *KEPT_LIVE)])
    position = {model._meta.db_table: index for index, model in enumerate(models)}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT c.relname, p.proname, p.prosrc FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_proc p ON p.oid = t.tgfoid WHERE NOT t.tgisinternal AND c.relname = ANY(%s) "
            "AND t.tgtype & 2 = 2 AND t.tgtype & 4 = 4", [list(position)])
        guards = cursor.fetchall()
    early = {(table, function, read) for table, function, source in guards if function not in READS_A_LATER_TABLE
             for read in re.findall(r"(?:FROM|JOIN)\s+(\w+)", source) if position.get(read, -1) > position[table]}
    assert not early, f"order these in dependency_order.SEMANTIC_DEPENDENCIES, or review the guard: {sorted(early)}"


def test_a_closed_judging_round_comes_back(settings, monkeypatch, tmp_path):
    world = pairwise_world(settings, monkeypatch, projects=3, judges=1)
    pairwise = pairwise_round(world, min_reviews=3)
    judge_command(world, 0, "next", pairwise)  # opening gave a first project; viewing it selects the second
    judge_command(world, 0, "compare", pairwise, outcome="current")
    ranked = _model("JudgingRound").objects.create(event=world.event, key="ranked", mode="top3")
    _model("JudgingCriterion").objects.create(round=ranked, key="craft", label="Craft", weight=1, anchors={})
    ranked.state = "open"
    ranked.save()
    assignment = _model("JudgeAssignment").objects.create(
        event=world.event, round=ranked, judge_role_assignment_id=world.roles[0], submission_snapshot_id=world.snapshots[0])
    ballot = _model("JudgeRankingBallot").objects.create(
        event=world.event, round=ranked, judge_id=world.roles[0], batch="main", submitted_at=timezone.now())
    choice = _model("JudgeRankingChoice").objects.create(ballot=ballot, assignment=assignment, rank=1)
    _model("JudgingRound").objects.filter(event=world.event).update(state="closed")
    # A submission and its newest snapshot point at each other; amendments point backwards.
    submission = _model("HackathonSubmission").objects.get(snapshots__pk=world.snapshots[0])
    _model("HackathonSubmission").objects.filter(pk=submission.pk).update(current_snapshot_id=world.snapshots[0])

    _round_trip(world.space, tmp_path)

    assert _model("JudgePairwiseComparison").objects.filter(round=pairwise).count() == 1
    assert _model("JudgeRankingChoice").objects.filter(pk=choice.pk).exists()
    submission.refresh_from_db()
    assert submission.current_snapshot_id == world.snapshots[0]
    # Outside a restore the same guard still refuses.
    with pytest.raises(DatabaseError), transaction.atomic():
        _model("JudgingCriterion").objects.create(round=ranked, key="late", label="Late", weight=1, anchors={})


def test_the_setting_of_one_space_admits_nothing_in_another(settings, monkeypatch):
    world = pairwise_world(settings, monkeypatch, projects=1, judges=1)
    closed = _model("JudgingRound").objects.create(event=world.event, key="closed", mode="weighted_1_5", state="closed")
    with pytest.raises(DatabaseError), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, str(world.space.pk + 1)])
        _model("JudgingCriterion").objects.create(round=closed, key="late", label="Late", weight=1, anchors={})


def test_an_expired_project_file_comes_back_with_its_reservation(settings, monkeypatch, tmp_path):
    world = pairwise_world(settings, monkeypatch, projects=1, judges=0)
    snapshot = _model("SubmissionSnapshot").objects.get(pk=world.snapshots[0])
    token, now = uuid4().hex, timezone.now()
    asset = _model("SubmissionAsset").objects.create(
        event=world.event, submission=snapshot.submission, team=snapshot.submission.team, kind="image",
        original_filename="rover.png", extension="png", subtype="png", declared_mime="image/png", declared_bytes=1,
        effective_cap=1, actual_bytes=1, canonical_mime="image/png", uploaded_by=world.manager, sha256="a" * 64,
        staging_key=f"b16/{token}/s", verification_key=f"b16/{token}/v", object_key=f"b16/{token}/o",
        state="ready", ready_at=now, scan_status="skipped", expires_at=now + timedelta(hours=1), reserved_bytes=0)
    _model("SnapshotAsset").objects.create(snapshot=snapshot, asset=asset)
    _model("EventAssetObligation").objects.create(
        asset_uuid=asset.public_id, asset_label="events.SubmissionAsset", asset_id_snapshot=asset.pk,
        event_id_snapshot=world.event.pk, makerspace_id_snapshot=world.space.pk, object_key=asset.object_key,
        staging_key=asset.staging_key, verification_key=asset.verification_key, initial_bytes=1)
    consent = _model("GalleryConsent").objects.create(
        event=world.event, team=snapshot.submission.team, snapshot=snapshot)
    item = _model("GalleryConsentItem").objects.create(consent=consent, asset=asset, active=True, generation=1)
    publication = _model("GalleryPublication").objects.create(event=world.event, published_at=now)
    entry = _model("GalleryEntry").objects.create(
        event=world.event, publication=publication, snapshot=snapshot, title="Rover",
        description="A rover", metadata_generation=1)
    shown = _model("GalleryEntryAsset").objects.create(entry=entry, asset=asset, consent_generation=1)
    _model("SubmissionAsset").objects.filter(pk=asset.pk).update(state="expired", expired_at=now, deleted_at=now)

    _round_trip(world.space, tmp_path)

    assert _model("SnapshotAsset").objects.filter(snapshot=snapshot, asset_id=asset.pk).exists()
    assert _model("GalleryConsentItem").objects.filter(pk=item.pk).exists()
    assert _model("GalleryEntryAsset").objects.filter(pk=shown.pk).exists()
    with pytest.raises(DatabaseError), transaction.atomic():
        asset.pk, asset._state.adding = None, True
        asset.save(force_insert=True)  # outside a restore the identity stays reserved


def test_a_correction_followed_by_another_check_in_comes_back(tmp_path):
    from apps.events.models import EventCheckInEvent, EventRegistration
    from apps.events.models_attendance import EventAttendanceCorrection
    from tests.events.checkin_helpers import make_event, make_space, make_staff, register

    space = make_space("restore-correction")
    event = make_event(space)
    person = register(event, email="corrected@example.test")
    scan = EventCheckInEvent.objects.create(event=event, makerspace=space, registration=person, source="legacy")
    manager = make_staff(space)
    EventRegistration.objects.filter(pk=person.pk).update(attendance_revision=1)  # as the correction saves it
    correction = EventAttendanceCorrection.objects.create(
        event=event, registration=person, attendance_revision=1, invalidated_through_checkin_id=scan.pk, actor=manager)
    EventRegistration.objects.filter(pk=person.pk).update(status="attended", attendance_revision=2)
    _round_trip(space, tmp_path)
    assert EventAttendanceCorrection.objects.filter(pk=correction.pk).exists()


def test_a_reported_print_job_keeps_its_material_use(tmp_path):
    from apps.devices.models import PrinterJobConsumption
    from apps.devices.services_printer_apply import report_result
    from apps.machines.models import MachineConsumable
    from tests.devices.printer_helpers import printer_case, result_payload

    case = printer_case("restore-printer", auto=True, leased=True)
    stock = MachineConsumable.objects.create(machine=case["machine"], measurement="grams", label="PLA", remaining=100)
    report_result(case["principal"], case["job"].pk, result_payload(
        case, consumptions=[{"machine_consumable_id": stock.pk, "quantity": "2.00"}]))
    used = PrinterJobConsumption.objects.get(job=case["job"])
    _round_trip(case["space"], tmp_path)
    assert PrinterJobConsumption.objects.get(pk=used.pk).quantity == used.quantity
