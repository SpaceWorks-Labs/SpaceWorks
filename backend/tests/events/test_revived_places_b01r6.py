"""B01 r6 F2: undoing a cancellation or giving a cancelled row to crew drops the old answer (no database)."""
from unittest.mock import create_autospec
import inspect
from contextlib import nullcontext
from types import SimpleNamespace

from apps.encryption import events_admission
from apps.events import attendance_confirmation, services, services_registration_tools as tools
from apps.events import notice_admission, organization_audience, person_admission
from apps.events.contributions import crew_workflow
from apps.events.models import EventRegistration
from apps.makerspaces import minors_guard


def _cleared(monkeypatch):
    seen = []
    monkeypatch.setattr(attendance_confirmation, "clear_for_new_place", lambda row, *, actor: seen.append(row))
    return seen


def test_undoing_a_cancellation_drops_the_old_reply(monkeypatch):
    seen = _cleared(monkeypatch)
    none = SimpleNamespace(filter=lambda *a, **kw: SimpleNamespace(exists=lambda: False))
    event = SimpleNamespace(pk=1, makerspace_id=5, makerspace=SimpleNamespace(pk=5), registration_audience="accounts",
                            registrations=SimpleNamespace(exclude=lambda **kw: none))
    row = SimpleNamespace(pk=3, ticket_type=None, ticket_type_id=None, member=None, member_id=None, email="a@b.test",
                          email_hash_generation_id=None, registered_via_makerspace=None, version=1,
                          save=lambda **kw: None)
    monkeypatch.setattr(tools, "_lock", lambda registration, actor: (event, row))
    for name in ("require_ordinary_transition", "has_registration_charge", "has_registration_consumption",
                 "require_staff_registration_access", "select_ticket", "fresh_registration_status",
                 "require_exact_restore", "calendar_registration_changed"):
        monkeypatch.setattr(tools, name, lambda *a, **kw: False)
    monkeypatch.setattr(tools, "require_restorable", lambda *a, **kw: "pending_approval")
    monkeypatch.setattr(tools, "registration_is_open", lambda *a: True)
    monkeypatch.setattr(notice_admission, "home_space_binding", lambda *a: nullcontext())
    monkeypatch.setattr(organization_audience, "require_queued_admission", create_autospec(organization_audience.require_queued_admission, return_value=None))
    for name in ("_audit", "notify_event_lifecycle"):
        monkeypatch.setattr(services, name, lambda *a, **kw: None)
    monkeypatch.setattr(services, "_refresh", lambda value: value)

    inspect.unwrap(tools.restore_registration)(row, actor=None)

    assert seen == [row] and row.status == "pending_approval"


def test_a_crew_place_on_a_cancelled_row_drops_the_old_reply(monkeypatch):
    seen = _cleared(monkeypatch)
    existing = SimpleNamespace(status="cancelled", version=1, email="", phone="", save=lambda: None, pk=3)
    monkeypatch.setattr(EventRegistration, "objects", SimpleNamespace(select_for_update=lambda: SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(first=lambda: existing))))
    monkeypatch.setattr(crew_workflow, "EventCrewMember", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: None)))))
    monkeypatch.setattr(events_admission, "outside_fence", nullcontext)
    monkeypatch.setattr(minors_guard, "require_minor_clearance", lambda *a, **_more: None)
    monkeypatch.setattr(person_admission, "shares_contact", lambda *a: False)
    monkeypatch.setattr("apps.events.services_calendar.calendar_registration_changed", lambda row: None)
    monkeypatch.setattr(crew_workflow.audit, "record", lambda *a, **kw: None)
    member = SimpleNamespace(display_name="Member", username="m")
    crew = SimpleNamespace(pk=2, member=member, state="approved", registration=None)

    crew_workflow.place_locked(SimpleNamespace(pk=1, makerspace=None), crew, None)

    assert seen == [existing]
