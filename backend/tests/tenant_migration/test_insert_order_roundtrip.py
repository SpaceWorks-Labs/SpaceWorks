"""Rows whose insert guard reads a table no foreign key names survive a real import (decision 2202).

Needs PostgreSQL 16: the guards are triggers.
"""
import pytest
from django.apps import apps
from django.db import connection, transaction
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import _delete_all, portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db(transaction=True)
URL = "https://code.example.test/rover"


def _model(name):
    return apps.get_model("events", name)


def _corrected_scan(event, person, user):
    # An earlier, unrelated scan keeps source and target check-in numbers apart.
    scans = [_model("EventCheckInEvent").objects.create(
        event=event, makerspace=event.makerspace, registration=person, source="legacy") for _ in range(2)]
    # The trigger accepts a correction only for the revision the registration has at that moment.
    type(person).objects.filter(pk=person.pk).update(attendance_revision=1)
    _model("EventAttendanceCorrection").objects.create(
        event=event, registration=person, attendance_revision=1,
        invalidated_through_checkin_id=scans[-1].pk, actor=user)
    type(person).objects.filter(pk=person.pk).update(status="attended", attendance_revision=2)
    return scans[-1].operation_id


def _published_project(event, user):
    from apps.events.submissions.pii import prepare_documents
    from apps.events.submissions.workflow import canonical_digest

    with transaction.atomic():
        application = _model("HackathonApplication").objects.create(event=event, member=user)
        team = _model("HackathonTeam").objects.create(event=event, leader=user, name="Portable makers")
        _model("HackathonTeamMember").objects.create(
            event=event, team=team, member=user, application=application, creator=user, state="active")
    answers = {"version": 2, "form_id": "portable-form", "form_revision": 1, "answers": []}
    document = {"title": "Rover", "form_answers": answers, "asset_ids": [], "links": []}
    with prepare_documents(event.pk):
        project = _model("HackathonSubmission").objects.create(event=event, team=team, form_answers=answers)
        snapshot = _model("SubmissionSnapshot").objects.create(
            submission=project, sequence=1, submitted_by=user, project=document, sealed_member_ids=[user.pk],
            content_sha256=canonical_digest({"project": document, "members": [user.pk]}))
    # A submitted project points at its newest snapshot, which points back at the project.
    _model("HackathonSubmission").objects.filter(pk=project.pk).update(current_snapshot=snapshot)
    values = {"kind": "code", "url": URL, "provider": "other", "public_requested": True}
    link = _model("SubmissionLink").objects.create(submission=project, **values)
    _model("SnapshotLink").objects.create(snapshot=snapshot, link=link, **values)
    consent = _model("GalleryConsent").objects.create(event=event, team=team, snapshot=snapshot)
    _model("GalleryConsentItem").objects.create(consent=consent, link=link, active=True, generation=1)
    publication = _model("GalleryPublication").objects.create(event=event, published_at=timezone.now())
    entry = _model("GalleryEntry").objects.create(event=event, publication=publication, snapshot=snapshot,
                                                  title="Rover", description="A rover", metadata_generation=1)
    _model("GalleryEntryLink").objects.create(entry=entry, link=link, url=URL, kind="code", consent_generation=1)


def test_a_corrected_check_in_and_a_published_gallery_survive_an_import(memory_objects):  # noqa: F811
    def prepare(space, user, _request):
        event = space.events.get()
        _published_project(event, user)
        return _corrected_scan(event, event.registrations.get(), user)

    with enabled_encryption():
        user, source = make_user("insert-order"), make_space("insert-order")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, {"private": "versioned", "public_image": "versioned"})
            # One database stands in for two deployments: clear the source project's protectors.
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SET LOCAL app.allow_immutable_delete='on'")
                for name in ("GalleryPublication", "GalleryConsent", "HackathonSubmission"):
                    _delete_all(_model(name))
            case.release_non_regenerable_identities()
            result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                        target_identity={"name": "Moved", "slug": "moved-insert-order"})

    target = Makerspace.objects.get(pk=result.target_makerspace_id)
    correction = _model("EventAttendanceCorrection").objects.get(event__makerspace=target)
    scan = _model("EventCheckInEvent").objects.get(pk=correction.invalidated_through_checkin_id)
    assert scan.makerspace_id == target.pk and scan.operation_id == case.source_data
    project = _model("HackathonSubmission").objects.get(event__makerspace=target)
    assert project.current_snapshot_id == project.snapshots.get().pk
    link = _model("SnapshotLink").objects.get(snapshot__submission__event__makerspace=target).link_id
    assert _model("GalleryConsentItem").objects.get(consent__event__makerspace=target).link_id == link
    assert _model("GalleryEntryLink").objects.get(entry__event__makerspace=target).link_id == link
