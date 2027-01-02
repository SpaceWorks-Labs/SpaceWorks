"""FIX-776 (decision 627): a certificate prints the day it was issued on the SPACE's clock, frozen at issuance."""
from datetime import datetime, timezone as dt_timezone

import pytest
from django.utils import timezone

from apps.events.certificates.merge import merge_values
from apps.events.models_certificates import EventAttendanceCertificate
from apps.makerspaces.models import Makerspace
from tests.events.checkin_helpers import make_member, register
from tests.idcards_best.certs.helpers import ended_event, issue

pytestmark = pytest.mark.django_db(transaction=True)

# 02:30 UTC on 20 October is 22:30 on 19 October in New York (EDT, UTC-4).
LATE_EVENING_NY = datetime(2026, 10, 20, 2, 30, tzinfo=dt_timezone.utc)


def issued_late_evening(monkeypatch, slug):
    space, event = ended_event(slug)
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    registration = register(event, make_member(space), status="attended")
    monkeypatch.setattr(timezone, "now", lambda: LATE_EVENING_NY)
    return space, issue(event, "registration", registration.pk)


def test_evening_issuance_west_of_utc_prints_the_space_local_day(monkeypatch):
    _, row = issued_late_evening(monkeypatch, "cert-date-ny")
    assert row.issued_at == LATE_EVENING_NY
    assert row.layout_snapshot["merge"]["issue_date"] == "19 October 2026"
    assert merge_values(row)["issueDate"] == "19 October 2026"  # not the stored UTC day, 20 October


def test_reproduction_keeps_the_frozen_date_when_the_space_zone_changes_later(monkeypatch):
    space, row = issued_late_evening(monkeypatch, "cert-date-repro")
    Makerspace.objects.filter(pk=space.pk).update(timezone="Pacific/Auckland")
    reloaded = EventAttendanceCertificate.objects.get(pk=row.pk)
    assert merge_values(reloaded)["issueDate"] == "19 October 2026" == merge_values(row)["issueDate"]


def test_certificate_issued_before_the_freeze_reproduces_its_original_utc_date(monkeypatch):
    _, row = issued_late_evening(monkeypatch, "cert-date-legacy")
    legacy = EventAttendanceCertificate.objects.get(pk=row.pk)
    legacy.layout_snapshot["merge"].pop("issue_date")
    assert merge_values(legacy)["issueDate"] == "20 October 2026"  # the bytes it was originally rendered with


def test_print_job_sheet_prints_the_space_local_day(monkeypatch):
    """627 again: a badge print job created at 22:30 in New York prints 19 October, not the stored UTC day."""
    from types import SimpleNamespace as NS
    from apps.events.certificates import print_workflow

    class Rows(list):
        def select_related(self, *_):
            return self

        def first(self):
            return None

    class Resources:
        def filter(self, **kwargs):
            return Rows([NS(pk=9, registration_id=1, credential_generation=1,
                         registration=NS(pk=1, member_id=2, name="Ada"))]) if kwargs.get("kind") == "qr" else Rows()

    monkeypatch.setattr("apps.events.contributions.crew_reads.crew_labels", lambda event, ids: {})
    event = NS(title="Hack", starts_at=LATE_EVENING_NY, makerspace=NS(name="Space", timezone="America/New_York"),
               timezone_name="Europe/London")
    job = NS(resources=Resources(), event=event, event_id=1, created_at=LATE_EVENING_NY, expires_at=LATE_EVENING_NY,
             template_revision_id=1, stock="s")
    (snapshot,) = print_workflow.snapshots(job)
    assert dict(snapshot.authorized_fields)["issueDate"] == "19 October 2026"
    assert dict(snapshot.authorized_fields)["eventDate"] == "20 October 2026"  # the event's own clock
