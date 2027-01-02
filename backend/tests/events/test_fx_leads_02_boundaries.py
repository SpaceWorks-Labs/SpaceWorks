"""Regression coverage for audit leads in admission, notices and settings."""

from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError


def test_booking_decision_surfaces_an_unrelated_integrity_failure(monkeypatch):
    from apps.events import booking_decision_service as decisions

    error = IntegrityError("unrelated check constraint")
    create = Mock(side_effect=error)
    monkeypatch.setattr(decisions, "_create_once", create)
    with pytest.raises(IntegrityError) as caught:
        decisions.create_decision(None, None, 1, booking_id=2, operation_id=uuid4(),
            expected_generation=None, expected_revision=0, expected_events_epoch=None,
            expected_bookings_epoch=None)
    assert caught.value is error
    assert create.call_count == 1


def test_stored_invalid_email_has_a_typed_admission_error():
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_inputs import AdmissionSelection, effective_contacts

    with pytest.raises(ProgrammeError) as caught:
        effective_contacts(SimpleNamespace(email="old-invalid-email", phone="1234"), AdmissionSelection({}))
    error = caught.value
    assert (error.status_code, error.detail["code"]) == (400, "invalid_contact")
    assert set(error.detail["fields"]) == {"email"}


def test_admission_notice_requires_a_local_member_path():
    from apps.events.hackathons.admission_notifications import render_notice

    assert render_notice(kind="application_submitted", application_url="/member/events")["action_url"] == "/member/events"
    with pytest.raises(ValueError, match="must be a local member path"):
        render_notice(kind="application_submitted", application_url="/member\\events")


@pytest.mark.parametrize(("field", "value"), [("label", 7), ("guidance", []), ("key", True)])
def test_admission_criteria_reject_non_text_fields(field, value):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.admission_stages import validate_criteria

    row = {"key": "quality", "label": "Quality", "guidance": ""}
    assert validate_criteria([row]) == [row]
    with pytest.raises(ProgrammeError) as caught:
        validate_criteria([{**row, field: value}])
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "invalid_criteria")


def test_submission_lookup_uses_the_callers_event_and_team(monkeypatch):
    from apps.events.contracts.admission_registration import has_submission
    from apps.events.submissions import admission_reopen

    lookup = Mock(return_value=True)
    monkeypatch.setattr(admission_reopen, "has_submission", lookup)
    assert has_submission(team_id=17, event_id=21) is True
    lookup.assert_called_once_with(team_id=17, event_id=21)


def test_submission_boundary_declares_preflight():
    from inspect import signature

    from apps.events.submissions.boundary_runtime import ProgrammeBoundary
    from apps.events.submissions.ports import SubmissionBoundary

    params = tuple(signature(SubmissionBoundary.preflight).parameters)
    assert params == tuple(signature(ProgrammeBoundary.preflight).parameters)
    assert params == ("self", "actor", "event_id", "team_id", "action")


def test_form_schema_documents_the_optional_printable_flag():
    from apps.forms_schema.openapi import FORM_V2_EDITOR_SCHEMA

    question = FORM_V2_EDITOR_SCHEMA["properties"]["questions"]["items"]
    assert question["properties"]["printable"] == {"type": "boolean", "default": False}
    assert "printable" not in question["required"]


def test_legacy_non_object_requirements_are_refused():
    from apps.events.contributions.serializers_management import requirements

    with pytest.raises(ValidationError) as caught:
        requirements(None)
    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {"requirements": "invalid"}


def test_holder_photo_upload_is_bound_to_card_kind_and_uploader(monkeypatch):
    from apps.card_designs import photos

    card = SimpleNamespace(pk=12, makerspace_id=6, makerspace=object(),
                          _meta=SimpleNamespace(model_name="eventidcard"))
    actor = SimpleNamespace(pk=34)
    presign_staging = Mock(return_value={"url": "https://storage.example.test/staging"})
    monkeypatch.setattr(photos, "check_upload_headroom", lambda space: None)
    monkeypatch.setattr(photos, "presign_staging", presign_staging)
    upload = photos.presign(card, "image/png", actor=actor)
    photos._valid_key(card, upload["object_key"], actor)
    same_id_other_model = SimpleNamespace(**{**vars(card), "_meta": SimpleNamespace(model_name="programmecard")})
    for target, uploader in [(card, SimpleNamespace(pk=35)), (same_id_other_model, actor)]:
        with pytest.raises(ValidationError) as caught:
            photos._valid_key(target, upload["object_key"], uploader)
        assert caught.value.status_code == 400
        assert caught.value.get_codes() == {"object_key": "invalid"}


def test_holder_photo_presign_throttle_is_opt_in(settings, monkeypatch):
    from rest_framework.throttling import ScopedRateThrottle

    from apps.card_designs.views_holder_photo import HolderPhotoAttachThrottle, MyCardPhotoView

    deny = Mock(return_value=False)
    monkeypatch.setattr(ScopedRateThrottle, "allow_request", deny)
    throttle = HolderPhotoAttachThrottle()
    request = SimpleNamespace(method="POST")
    settings.CARD_HOLDER_PHOTO_PRESIGN_THROTTLE_ENABLED = False
    assert throttle.allow_request(request, MyCardPhotoView()) is True
    deny.assert_not_called()
    settings.CARD_HOLDER_PHOTO_PRESIGN_THROTTLE_ENABLED = True
    assert throttle.allow_request(request, MyCardPhotoView()) is False
    deny.assert_called_once()


def test_certificate_ready_does_not_send_after_proof_withdrawal(monkeypatch):
    from apps.events.certificates import notifications

    row = SimpleNamespace(event=SimpleNamespace(makerspace=object()), recipient_member=object())
    monkeypatch.setattr(notifications.EventAttendanceCertificate.objects, "filter", Mock(
        return_value=Mock(select_related=Mock(return_value=Mock(first=Mock(return_value=row)))),
    ))
    monkeypatch.setattr(notifications, "is_servable", lambda space: True)
    monkeypatch.setattr(notifications, "module_enabled", lambda space, module: True)
    require_read = Mock(side_effect=NotFound())
    monkeypatch.setattr("apps.events.certificates.subjects.require_read", require_read)
    envelope = SimpleNamespace(event="certificate_ready", context={"certificate_id": 1, "event_id": 2},
                               recipient_id=3, revision=1)
    assert notifications.eligible(envelope) is False
    require_read.assert_called_once_with(row, row.recipient_member)


def test_masked_guest_search_does_not_query_guest_pii(monkeypatch):
    from apps.events import staff_list_specs, views_staff_lists
    from apps.events.models_registration import EventRegistration

    rows = Mock(side_effect=AssertionError("search of masked guest data"))
    monkeypatch.setattr(EventRegistration.objects, "filter", rows)
    spec, project = staff_list_specs.SPECS["guests"]
    event = SimpleNamespace(makerspace_id=7)
    request = SimpleNamespace(user=object())
    monkeypatch.setattr(views_staff_lists, "resolve", lambda *args: (event, spec, project, {"q": "Guest"}))
    monkeypatch.setattr(views_staff_lists, "columns_for", lambda spec, event: [])
    monkeypatch.setattr("apps.accounts.pii_presentation.pii_visible", lambda *args, **_more: False)
    page = Mock(return_value=object())
    monkeypatch.setattr(views_staff_lists, "paginated", page)
    views_staff_lists.EventStaffList().get(request, 1, "guests")
    assert page.call_args.args[1] == []
    assert page.call_args.kwargs["pii_masked"] is True
    rows.assert_not_called()


def test_pay_link_records_what_the_mail_did(monkeypatch):
    from apps.events import orders_pay_link

    steps = []
    event = SimpleNamespace(title="Workshop", makerspace_id=4, makerspace=SimpleNamespace(name="Space", pk=4))
    member = SimpleNamespace(email="member@example.test", pk=2)
    registration = SimpleNamespace(event=event, member=member, member_id=2, pk=1)
    payment = SimpleNamespace(pk=5, makerspace=event.makerspace, currency="USD", amount=20)

    @contextmanager
    def boundary(*args, **kwargs):
        steps.append("admit")
        yield

    monkeypatch.setattr(orders_pay_link, "makerspace_write_boundary", boundary)
    monkeypatch.setattr(orders_pay_link, "record", lambda *args, **kwargs: steps.append("audit"))
    monkeypatch.setattr(orders_pay_link, "member_payments_url", lambda space: "/member/payments")
    monkeypatch.setattr("apps.events.services_checkin.pending_ticket_charge", lambda row: payment)
    monkeypatch.setattr("apps.payments.availability.online_payments_enabled", lambda *args: False)
    monkeypatch.setattr(orders_pay_link, "_words", lambda *args: ("Subject", "Text"))
    monkeypatch.setattr("apps.integrations.mail_outcome.send_now",
                        lambda values: steps.append("mail") or {"sent": True, "reason": ""})
    url, delivery = orders_pay_link.pay_link(registration, actor=object(), send=True)
    assert (url, delivery["sent"]) == ("/member/payments", True)
    assert steps == ["mail", "admit", "audit"]


@pytest.mark.django_db
def test_duplicate_add_on_variant_refuses_without_creating_an_add_on():
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import ticketed_event
    from tests.refusal_helpers_mod2b import refused

    _, event, staff, _ = ticketed_event()
    response = client_for(staff).post(reverse("admin-event-addons", kwargs={"pk": event.pk}),
        {"name": "Shirt", "variants": [{"label": "Small"}, {"label": "Small"}]}, format="json")
    refused(response, 400, "duplicate_variant")
    assert not event.addons.exists()


@pytest.mark.django_db
def test_expired_event_helper_source_does_not_appear_in_live_projections():
    from apps.events import event_authority_page, staff_payload
    from apps.events.contributions.models_roles import EventGrantEntitlement, EventRoleAssignment
    from tests.events.orders_helpers import ticketed_event, verified
    from tests.events.manual_grant_fixture import create_manual_grant

    space, event, staff, _ = ticketed_event()
    helper = verified("fx-expired-source")
    grant = create_manual_grant(makerspace=space, event=event, user=helper, granted_by=staff,
                                permissions=["manage_registrations", "check_in"])
    EventGrantEntitlement.objects.filter(grant=grant).update(permissions=["manage_registrations"])
    role = EventRoleAssignment.objects.create(event=event, makerspace=space, member=helper,
        role="volunteer", state="approved", approved_by=staff)
    EventGrantEntitlement.objects.create(grant=grant, makerspace=space, event=event, source_kind="role",
        role_assignment=role, permissions=["check_in"], created_by=staff,
        valid_until=timezone.now() - timedelta(minutes=1))
    # The cached union still contains both. Consumers must display only the live source's permissions.
    assert event_authority_page.authority_for_page(helper, [event])[(event._meta.label, event.pk)] == (
        False, ["manage_registrations"],
    )
    assert staff_payload.granted_event_entries(helper)[0]["permissions"] == ["manage_registrations"]
