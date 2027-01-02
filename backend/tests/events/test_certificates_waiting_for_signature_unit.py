"""Certificates that wait for a signatory do not take the places of a render run, and come back when the last signature
is there (R31 N4). No database."""
from types import SimpleNamespace as Row

import pytest

from apps.events.certificates import signatories
from apps.events.certificates.signatory_models import EventCertificateSignatoryApproval as Approval
from apps.operations.cloud_jobs import rotation
from tests.closed_space_helpers import sweep_queries


class Certificates:
    """The certificates of the designs given, as (event, design revision, printed signatures)."""

    def __init__(self, *designs):
        self.designs, self.found = designs, None

    def filter(self, *conditions, **_wanted):
        self.found = conditions[0] if conditions else None
        return self

    def order_by(self):
        return self

    def values_list(self, *_fields):
        return self

    def distinct(self):
        return self.designs

    def values(self, _field):
        return [dict(part.children) for part in self.found.children if not isinstance(part, tuple)] or [
            dict(self.found.children)] * (("pk__in", ()) not in self.found.children)


@pytest.fixture
def signed(monkeypatch):
    """The (signatory, design revision, details version) that were approved."""
    approved = set()
    monkeypatch.setattr(signatories, "approval_required", lambda _event: True)
    monkeypatch.setattr(Approval, "objects", Row(filter=lambda **row: Row(exists=lambda: (
        row["signatory_id"], row["template_revision_id"], row["signatory_version"]) in approved)))
    return approved


def test_a_certificate_waits_until_its_last_signatory_approved_these_details(signed):
    design = (1, 30, {"1": {"signatory_id": 4, "version": 2}, "2": {"signatory_id": 5, "version": 1}})
    rows = Certificates(design, (1, 31, {}), (2, 32, None))
    waits = [{"event_id": 1, "template_revision_id": 30, "layout_snapshot__signatures": design[2]}]
    assert signatories.waiting_for_signatories(rows) == waits
    signed |= {(4, 30, 2), (5, 30, 9)}  # the second one approved other details
    assert signatories.waiting_for_signatories(rows) == waits
    signed.add((5, 30, 1))
    assert signatories.waiting_for_signatories(rows) == []


def full_server(monkeypatch):
    from apps.events import tasks_sweeps
    from apps.events.certificates.tasks import resume_certificates

    seen = []
    monkeypatch.setattr(tasks_sweeps, "take_ids", lambda _name, rows, *, limit: seen.append(str(rows.query)) or [])
    sweep_queries(monkeypatch, resume_certificates.run)
    return seen


def managed_cloud(monkeypatch):
    from apps.events.tasks_cloud import resume_certificates_task

    seen, real = {}, rotation.batch
    monkeypatch.setattr(rotation, "batch", lambda rows, label, limit: seen.update({label: str(rows.query)}) or real(
        rows, label, limit))
    sweep_queries(monkeypatch, resume_certificates_task.run)
    return [seen["event-certificate-resume"]]


@pytest.mark.parametrize("sweep", [full_server, managed_cloud])
def test_the_sweep_takes_its_batch_without_those_that_wait(monkeypatch, sweep):
    monkeypatch.setattr(signatories, "waiting_for_signatories", lambda _rows: [77], raising=False)
    sql, = sweep(monkeypatch)
    assert 'NOT ("events_eventattendancecertificate"."id" IN (77))' in sql


def test_the_question_is_asked_only_about_events_that_want_approval(monkeypatch):
    from apps.events.models_certificates import EventAttendanceCertificate

    asked = sweep_queries(monkeypatch, lambda: signatories.waiting_for_signatories(
        EventAttendanceCertificate.objects.filter(status="pending")))
    assert len(asked) == 1 and "SELECT DISTINCT" in asked[0] and '"signatory_approval_required"' in asked[0]
