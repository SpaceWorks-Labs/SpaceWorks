from datetime import timedelta
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.models import (
    Event, EventPage, EventPageRevision, EventPageRevisionMember,
    EventSeries, EventSeriesCollaborator,
)
from apps.makerspaces.models import MemberProfile
from apps.tenant_migration.models import TenantDumpCapture
from apps.tenant_migration.tenant_dump_catalog import CATALOG_SCHEMA_SHA256
from apps.tenant_migration.tenant_dump_cross_tenant_verify import verify_lost_edge_manifest
from apps.tenant_migration.tenant_dump_derivation import derive_tenant_dump
from apps.tenant_migration.tenant_dump_derivation_manifest import _manifest
from apps.tenant_migration.tenant_dump_pii import MappedPiiFindings
from apps.tenant_migration.tenant_dump_raw import sanitize_record
from apps.tenant_migration.tenant_dump_source_projection import project_makerspace_source
from apps.tenant_migration.tenant_dump_sql import insert_rows
from tests.accounts.account_factories import make_membership
from tests.r2_superadmin_local.helpers import space, superadmin

pytestmark = pytest.mark.django_db


def _captured(space, actor):
    return TenantDumpCapture.objects.create(
        makerspace=space,
        requested_by=actor,
        status=TenantDumpCapture.Status.CAPTURED,
        source_makerspace_id=space.pk,
        source_makerspace_slug=space.slug,
        source_encryption_mode=False,
        catalog_digest=CATALOG_SCHEMA_SHA256,
        database_snapshot_at=timezone.now(),
        capture_completed_at=timezone.now(),
    )


def test_derivation_with_no_owned_staging_records_failure(settings, tmp_path):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.TENANT_DUMP_STAGING_DIR = str(tmp_path)
    capture = _captured(space("missing-dump-staging"), superadmin("missing-dump-staging"))

    with pytest.raises(RuntimeError, match="Lane D staging is missing its ownership marker"):
        derive_tenant_dump(capture.pk)

    capture.refresh_from_db()
    assert capture.status == TenantDumpCapture.Status.FAILED
    assert capture.refusal_code == "derivation_failed"
    failure = AuditLog.objects.get(
        action="tenant_migration.tenant_dump_derivation_failed",
        makerspace_id=capture.makerspace_id, target_id=str(capture.pk),
    )
    assert failure.meta["failure_detail"] == "Lane D staging is missing its ownership marker."


def test_dump_manifest_declares_foreign_series_collaborations_in_both_directions():
    source = space("series-disclosure-source")
    foreign = space("series-disclosure-foreign")
    actor = superadmin("series-disclosure")
    capture = _captured(source, actor)
    start = timezone.now()
    collaborations = {}
    for host, partner, lost_field in (
        (source, foreign, "makerspace"),
        (foreign, source, "series"),
    ):
        series = EventSeries.objects.create(
            makerspace=host, title="Collaborative series", recurrence_timezone="UTC",
            dtstart_local_date=start.date(), dtstart_local_time=start.time(),
            recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60,
        )
        grant = EventSeriesCollaborator.objects.create(
            series=series, makerspace=partner, status=EventSeriesCollaborator.Status.ACCEPTED,
        )
        collaborations[grant.pk] = lost_field

    projection = project_makerspace_source(source.pk, capture_id=capture.pk)
    build = SimpleNamespace(mapped_raw_sha256="a" * 64, sequence_state={})
    manifest = json.loads(json.dumps(_manifest(
        capture, build, (), projection, "b" * 64, pii_mode="plaintext",
        pii_findings=MappedPiiFindings(0, 0, 0, 0, 0), retained_keys=(), key_envelope=None,
    )))

    assert not projection.rows.get("events.EventSeriesCollaborator")
    losses = manifest["cross_tenant_lost_edges"]
    assert losses == [
        {
            "model_label": "events.EventSeriesCollaborator",
            "source_row_pk": pk,
            "field_name": collaborations[pk],
            "reason_code": "foreign_collaborator_dropped",
        }
        for pk in sorted(collaborations, key=str)
    ]
    assert verify_lost_edge_manifest(losses) is True


def test_dump_reloads_event_revision_slot_after_its_shared_profile_is_removed():
    source = space("shared-profile-page")
    foreign = space("shared-profile-foreign")
    person = User.objects.create_user(username="shared-profile-page-person")
    membership = make_membership(person, source)
    make_membership(person, foreign)
    profile = MemberProfile.objects.create(membership=membership)
    start = timezone.now()
    event = Event.objects.create(
        makerspace=source, title="Shared member event",
        starts_at=start, ends_at=start + timedelta(hours=1),
    )
    page = EventPage.objects.create(event=event, makerspace=source)
    slot_uuid = uuid4()
    # The deferred snapshot check wants the document to name exactly the revision's member slots.
    team = {"type": "team", "payload": {"entries": [{"kind": "member", "member_slot_id": str(slot_uuid)}]}}
    revision = EventPageRevision.objects.create(
        page=page, source_anchor_start=start, document={"editorial_document": {"sections": [team]}})
    slot = EventPageRevisionMember.objects.create(revision=revision, profile=profile, slot=slot_uuid)
    slot_id, slot_key = slot.pk, slot.slot

    projection = project_makerspace_source(source.pk, capture_id=uuid4())

    assert person.pk in projection.user_closure.stubbed_user_ids
    assert projection.rows["makerspaces.MemberProfile"] == ()
    projected_slot, = projection.rows["events.EventPageRevisionMember"]
    assert projected_slot["profile_id"] is None
    assert projected_slot["revision_id"] == revision.pk
    assert projected_slot["slot"] == slot_key

    with connection.cursor() as cursor:  # published history goes only under a purge authorization
        cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
        slot.delete()
        cursor.execute("SET LOCAL app.allow_immutable_delete = ''")
    profile.delete()
    sanitized = sanitize_record(EventPageRevisionMember, projected_slot)
    assert insert_rows("default", (sanitized,)) == 1
    connection.check_constraints(table_names=[EventPageRevisionMember._meta.db_table])
    restored = EventPageRevisionMember.objects.get(pk=slot_id)
    assert restored.profile_id is None
    assert restored.revision_id == revision.pk
    assert restored.slot == slot_key
