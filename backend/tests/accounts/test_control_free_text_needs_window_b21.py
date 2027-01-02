"""backend-B21 r7 L2 (decision 2370): words about one person need a personal data window in /control/."""
from types import SimpleNamespace

import pytest
from django.contrib import admin

from apps.accounts import admin_pii_masking as masking
from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.bookings.models import BookableSpace, Booking
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.return_models import RequesterAccountability, ReturnEvent
from apps.hardware_requests.self_checkout_models import PublicProblemReport
from apps.integrations.models import NotificationDeliveryLog
from apps.machines.models import Machine, MachineServiceRequest, MachineUsageEntry
from apps.makerspaces.models import MembershipRequest
from apps.notifications.models import Notification
from tests.accounts.test_control_pages_mask_personal_data_b21 import _read

WORDS = "Ada broke the saw"


def _rows():
    ada = User(pk=7, username="ada")
    job = ("changes_message", "description", "material_note", "member_note", "reason", "source_link", "urgent_reason")
    return [
        (Booking(pk=1, space=BookableSpace(pk=1, makerspace_id=4), decision_reason=WORDS), {"decision_reason"}),
        (HardwareRequest(pk=1, makerspace_id=4, requested_for=WORDS, rejection_reason=WORDS),
         {"requested_for", "rejection_reason"}),
        (PublicProblemReport(pk=1, makerspace_id=4, requester=ada, note=WORDS), {"note"}),
        (RequesterAccountability(pk=1, makerspace_id=4, requester=ada, description=WORDS), {"description"}),
        (ReturnEvent(pk=1, makerspace_id=4, remark=WORDS), {"remark"}),
        (NotificationDeliveryLog(pk=1, makerspace_id=4, text_body=WORDS, payload={"text": WORDS}), {"text_body", "payload"}),
        (Notification(pk=1, makerspace_id=4, title=WORDS, body=WORDS), {"title", "body"}),
        (MachineServiceRequest(pk=1, makerspace_id=4, **dict.fromkeys(job, WORDS)), set(job)),
        (MachineUsageEntry(pk=1, machine=Machine(pk=1, makerspace_id=4), reason=WORDS), {"reason"}),
        (MembershipRequest(pk=1, makerspace_id=4, changes_note=WORDS, decision_note=WORDS, hold_note=WORDS),
         {"changes_note", "decision_note", "hold_note"}),
    ]


@pytest.mark.parametrize("window", [False, True])
def test_words_about_a_person_need_a_window_on_the_space(monkeypatch, window):
    monkeypatch.setattr(masking, "pii_visible", lambda viewer, space: window and space == 4)
    for row, names in _rows():
        shown, listed = _read(monkeypatch, admin.site._registry[type(row)], row, names)
        expected = {name: getattr(row, name) if window else MASK for name in names}
        assert shown == expected, type(row).__name__
        assert {name: listed[name] for name in names & set(listed)} == {n: expected[n] for n in names & set(listed)}
        assert WORDS not in str(row)  # the page heading and the list of recent actions


@pytest.mark.parametrize("window", [False, True])
def test_why_an_account_is_restricted_needs_a_window_on_the_person(monkeypatch, window):
    monkeypatch.setattr(masking, "person_pii_visible", lambda viewer, person: window and person.pk == 7)
    row = User(pk=7, username="ada", restriction_reason=WORDS)
    shown, _listed = _read(monkeypatch, admin.site._registry[User], row, {"restriction_reason"})
    assert shown == {"restriction_reason": WORDS if window else MASK}


@pytest.mark.parametrize("window", [False, True])
def test_the_review_page_of_a_request_hides_what_it_is_for(monkeypatch, window):
    from apps.hardware_requests import admin_request_review as review
    page = admin.site._registry[HardwareRequest]
    row = SimpleNamespace(
        pk=1, requester_name="Ada", requester_contact_email="ada@example.test", requester_contact_phone="1",
        requested_for=WORDS, requester_contact_verified=True, makerspace="Lab", status="pending_approval",
        created_at=None, items=SimpleNamespace(all=list))
    monkeypatch.setattr(type(page), "_review_object", lambda self, request, pk: row)
    monkeypatch.setattr(type(page), "has_change_permission", lambda self, request, obj=None: True)
    monkeypatch.setattr(type(page), "pii_row_visible", lambda self, viewer, obj: window)
    monkeypatch.setattr(page.admin_site, "each_context", lambda request: {}, raising=False)
    monkeypatch.setattr(review, "TemplateResponse", lambda request, template, context: context)
    context = page.review_view(SimpleNamespace(method="GET", user=None), 1)
    assert context["hardware_request"]["requested_for"] == (WORDS if window else MASK)
