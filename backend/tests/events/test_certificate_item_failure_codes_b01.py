"""backend-B01 F2: which batch errors belong to one certificate, and their codes (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.db import OperationalError
from rest_framework.exceptions import NotFound, ValidationError

from apps.events.certificates import batch_notices, batches, item_failures, notifications
from apps.events.contributions.commands import active_member
from apps.events.contributions.errors import ProgrammeError, SubjectRefused
from apps.events.credentials.errors import CredentialKeyUnavailable


@pytest.mark.parametrize(("error", "code"), [
    (ValidationError({"layout": "x"}), "layout_does_not_fit"),
    (ValidationError({"layers": "x"}), "certificate_invalid"),
    (NotFound(), "certificate_ineligible"),
])
def test_a_deterministic_refusal_is_recorded_on_its_item(error, code):
    assert isinstance(error, item_failures.PERMANENT)
    assert item_failures.code_for(error) == code
    assert item_failures.reason_for(code)


@pytest.mark.parametrize("error", [
    OperationalError("x"), CredentialKeyUnavailable(), ProgrammeError("programme_unavailable", "x", status=503)])
def test_an_outage_is_left_to_the_retry(error):
    assert not isinstance(error, item_failures.PERMANENT)


class Items(list):
    def filter(self, **wanted):
        return Items(item for item in self if item.state == wanted.get("state", item.state))

    order_by = select_for_update = lambda self, *_: self
    exists = lambda self: bool(self)


def _restricted():
    active_member(SimpleNamespace(is_active=True, is_authenticated=True, access_status="restricted"))


def _no_hours():
    raise SubjectRefused("hours_unverified", "Verified contribution hours are required.")


@pytest.mark.parametrize("refuse", [_restricted, _no_hours])
def test_one_refused_person_fails_alone_and_the_batch_completes(monkeypatch, refuse):
    items = Items(SimpleNamespace(pk=pk, subject_kind="role_assignment", subject_id=pk, kind="volunteer_thanks", award_id=None,
                                  result_revision_id=None, state="queued", error_code="", certificate=None,
                                  save=lambda **_: None) for pk in (1, 2))
    batch = SimpleNamespace(pk=9, event_id=7, actor=object(), state="queued", items=items,
                            public_verification_enabled=False, save=lambda **_: None)
    rows = SimpleNamespace(get=lambda **_: batch)
    monkeypatch.setattr(batches, "CertificateIssueBatch", SimpleNamespace(objects=SimpleNamespace(
        select_related=lambda *_: rows, select_for_update=lambda: rows)))
    monkeypatch.setattr("apps.events.event_authority._active", lambda _: True)
    monkeypatch.setattr("apps.events.event_authority.get_event", lambda *_, **_more: None)
    monkeypatch.setattr("apps.events.services_capabilities.admit_capabilities", lambda *_, **__: None)
    monkeypatch.setattr(batches, "prepare_issuance", lambda *_, **__: SimpleNamespace(account_ids=()))
    monkeypatch.setattr(batches, "event_command", lambda *_, **__: nullcontext((SimpleNamespace(makerspace=None), None)))
    monkeypatch.setattr(batches, "record", lambda *_, **__: None)
    monkeypatch.setattr(batches, "transaction", SimpleNamespace(atomic=nullcontext))

    def create(_event, *, subject_id, **_):
        if subject_id == 1:
            refuse()
        return "certificate"
    monkeypatch.setattr(batches, "create_for_subject_locked", create)
    told = []
    monkeypatch.setattr(batch_notices, "tell_issuer", lambda _event, batch_id: told.append(batch_id))
    assert batches.run_chunk(9).state == "completed"
    assert [(item.state, item.error_code, item.certificate) for item in items] == [
        ("failed", "certificate_ineligible", None), ("completed", "", "certificate")]
    assert told == [9]
    batches.run_chunk(9)  # a repeated run of the finished batch
    assert told == [9]


def test_the_batch_notice_names_a_number_and_opens_that_batch(monkeypatch):
    monkeypatch.setattr(batch_notices, "local_link", lambda _space, kind, tail: f"/{kind}/{tail}")
    event = SimpleNamespace(pk=7, title="Hack night", makerspace=None)
    one, more = (batch_notices._copy(event, 9, count) for count in (1, 3))
    assert one["link"] == "/admin/events?event=7&eventTab=certificates&certificateBatch=9"
    assert one["text"].startswith("1 certificate for Hack night could not be issued.")
    assert more["text"].startswith("3 certificates for Hack night could not be issued.")


@pytest.mark.parametrize(("change", "allowed", "expected"), [
    ({}, True, True), ({}, False, False), ({"source_id": "8"}, True, False), ({"audience": "staff"}, True, False),
    ({"makerspace_id": 4}, True, False)])
def test_the_batch_notice_goes_only_to_an_issuer_who_may_still_open_it(monkeypatch, change, allowed, expected):
    event = SimpleNamespace(makerspace=object(), makerspace_id=3)
    batch = SimpleNamespace(pk=9, event=event, actor=object())
    found = SimpleNamespace(filter=lambda **_: SimpleNamespace(first=lambda: batch))
    monkeypatch.setattr("apps.events.certificates.models.CertificateIssueBatch",
                        SimpleNamespace(objects=SimpleNamespace(select_related=lambda *_: found)))
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _, **_more: True)
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *_: True)
    monkeypatch.setattr("apps.events.event_authority.can", lambda *_, **_more: allowed)
    envelope = SimpleNamespace(**{"event": batch_notices.EVENT, "audience": "member", "source_id": "9",
                                  "makerspace_id": 3, "recipient_id": 5, "context": {"batch_id": 9, "event_id": 7}, **change})
    assert batch_notices.eligible(envelope) is expected


def test_the_batch_notice_goes_to_the_inbox_unless_the_issuer_chose_otherwise(monkeypatch):
    from apps.integrations import notification_resolution
    envelope = SimpleNamespace(source_kind=batch_notices.SOURCE, event=batch_notices.EVENT, audience="member",
                               feature="events", makerspace=None, recipient=None)
    monkeypatch.setattr(notification_resolution, "preference_for", lambda *_: None)
    assert notification_resolution.selected_policy(envelope) == (["in_app"], False)


@pytest.mark.parametrize("refuse", [_restricted, _no_hours])
def test_a_notice_about_a_certificate_that_lapsed_is_withheld(monkeypatch, refuse):
    row = SimpleNamespace(event=SimpleNamespace(makerspace=None), recipient_member=object())
    found = SimpleNamespace(select_related=lambda *_: SimpleNamespace(first=lambda: row))
    monkeypatch.setattr(notifications, "EventAttendanceCertificate",
                        SimpleNamespace(objects=SimpleNamespace(filter=lambda **_: found)))
    monkeypatch.setattr(notifications, "is_servable", lambda _: True)
    monkeypatch.setattr(notifications, "module_enabled", lambda *_: True)
    monkeypatch.setattr("apps.events.certificates.subjects.require_read", lambda *_: refuse())
    envelope = SimpleNamespace(event="certificate_ready", context={}, recipient_id=3, revision=1)
    assert notifications.eligible(envelope) is False
