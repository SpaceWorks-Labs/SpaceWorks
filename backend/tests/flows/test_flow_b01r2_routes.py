"""Role, foreign-id and closed-state refusals for write routes the edit-flow matrix registers (backend-B01-r2 F11).

Each route here had tests for its own behaviour but none for one of these cells.
"""
import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.bookings.models import BookableSpace
from apps.operations.models import QrPrintBatch, StocktakeSession
from apps.space_controls.models import PlatformAnnouncement
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_issued_request, make_product, make_user

pytestmark = pytest.mark.django_db
REFUSED = {403, 404}


def _space(slug):
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    return live_space(slug, MODULE_KEYS)


def _client(space, username, role):
    return authenticated_client(staff_account(space, username, role))


def _outsiders(space, slug):
    """A community member of the space, and the manager of another space."""
    other = _space(f"{slug}-away")
    return _client(space, f"{slug}-member", "member"), _client(other, f"{slug}-foreign", "space_manager")


def _refused(clients, method, url, body=None):
    """Every client is concealed or denied, and nothing is audited."""
    before = AuditLog.objects.count()
    for client in clients:
        response = getattr(client, method)(url, body or {}, format="json")
        assert response.status_code in REFUSED, (url, response.status_code)
    assert AuditLog.objects.count() == before


def test_room_reactivation_is_refused_below_manager():
    space = _space("f11-room")
    room = BookableSpace.objects.create(makerspace=space, name="Closed room", is_active=False)
    _refused(_outsiders(space, "f11-room"), "post", reverse("admin-bookable-space-reactivate", args=[room.pk]))
    room.refresh_from_db()
    assert room.is_active is False


def test_event_id_card_reissue_is_refused_to_outsiders():
    from tests.events.test_card_routes_conditions_mod2b import world

    w = world("f11-reissue")
    clients = [_client(w.space, "f11-reissue-member", "member"), authenticated_client(w.outsider)]  # another space's manager
    _refused(clients, "post", reverse("admin-event-id-card-reissue", args=[w.card.pk]))


def test_required_quiz_refuses_outsiders_and_a_retired_machine():
    from tests.machines.eta_helpers import world

    w = world("f11-quiz")
    machine = w.machines[0]
    url = reverse("admin-machine-required-quiz", args=[machine.pk])
    _refused(_outsiders(w.space, "f11-quiz"), "patch", url, {"quiz_id": None})
    machine.is_active = False
    machine.save(update_fields=["is_active"])
    assert authenticated_client(w.staff).patch(url, {"quiz_id": None}, format="json").status_code == 409


def test_closing_a_failed_job_is_concealed_from_another_space():
    from tests.machines.eta_helpers import world
    from tests.machines.test_persona_fx_machines_board import failed

    w = world("f11-close")
    row = failed(w, "Theirs", "staff_decide")
    _refused(_outsiders(w.space, "f11-close"), "post", reverse("admin-machine-service-request-close-failed", args=[row.pk]))
    row.refresh_from_db()
    assert row.failure_outcome == "staff_decide"


def test_member_card_face_is_refused_to_outsiders_and_for_a_revoked_card():
    from tests.l3_local.helpers import card_space, client, manager
    from tests.parity_0120.o_b4.test_verify_staff_print_jobs import _card_with_token

    space = card_space("f11-face", features=("membership.card_desk_print",))
    sm = manager(space)
    card, _token = _card_with_token(space, sm)
    url = reverse("admin-member-card-print-face", args=[card.pk])
    _refused(_outsiders(space, "f11-face"), "get", url)
    revoke = reverse("admin-member-card-revoke", args=[card.pk])
    assert client(sm).post(revoke, {"reason": "revoked", "note": "Desk"}, format="json").status_code == 200
    assert client(sm).get(url).status_code == 403


def test_staff_card_face_is_refused_to_outsiders_and_for_a_revoked_card():
    from tests.admin_api.test_flow_staff_cards_1_0_0 import _staff_world

    space, manager, foreign, (first, *_rest) = _staff_world()
    space.enabled_features = [*space.enabled_features, "membership.card_desk_print"]
    space.save(update_fields=["enabled_features"])
    issued = manager.post(reverse("admin-staff-cards", args=[space.pk]), {"membership_id": first.pk}, format="json")
    assert issued.status_code == 201, issued.data
    url = reverse("admin-staff-card-print-face", args=[issued.data["id"]])
    _refused([_client(space, "f11-sface-member", "member"), foreign], "get", url)
    revoke = reverse("admin-staff-card-revoke", args=[issued.data["id"]])
    assert manager.post(revoke, {}, format="json").status_code == 200
    assert manager.get(url).status_code == 403


def test_platform_writes_are_refused_below_superadmin():
    space = _space("f11-platform")
    root = make_user("f11-platform-root", role=User.Role.SUPERADMIN, access_status="active")
    row = PlatformAnnouncement.objects.create(title="Notice", body="Body", created_by=root, starts_at=timezone.now())
    from apps.hosting_requests.models import HostingRequest

    hosting = HostingRequest.objects.create(space_name="F11", applicant_email="f11@example.test")
    manager = [_client(space, "f11-platform-manager", "space_manager")]
    _refused(manager, "post", reverse("admin-platform-announcement-retry-email", args=[row.pk]))
    _refused(manager, "post", reverse("admin-platform-hosting-request-resend-link", args=[hosting.pk]))
    _refused(manager, "post", reverse("admin-module-purge", args=[space.pk]),
             {"key": "qr_print_batches", "confirm": "qr_print_batches"})


def test_bulk_batch_items_refuse_outsiders_and_an_archived_batch():
    from tests.modules.switch_matrix_object_helpers import object_world

    space, manager, objects = object_world(False)
    batch = objects["batch"]
    product = make_product(space, name="Bulk refusal")
    url = reverse("qr-print-batch-items-bulk", args=[batch.pk])
    body = {"product_ids": [product.pk]}
    _refused(_outsiders(space, "f11-bulk"), "post", url, body)
    QrPrintBatch.objects.filter(pk=batch.pk).update(status=QrPrintBatch.Status.ARCHIVED)
    assert manager.post(url, body, format="json").status_code in {400, 409}
    assert not batch.items.exists()


def test_stocktake_cancel_and_line_removal_refuse_outsiders_and_a_second_cancel():
    space = _space("f11-count")
    manager = _client(space, "f11-count-manager", "space_manager")
    session = manager.post(reverse("stocktakes", args=[space.pk]), {}, format="json")
    assert session.status_code == 201, session.data
    pk = session.data["id"]
    product = make_product(space, name="Counted")
    line = manager.post(reverse("stocktake-count-lines", args=[pk]),
                        {"product_id": product.pk, "counted_quantity": 1}, format="json")
    assert line.status_code == 201, line.data
    cancel = reverse("stocktake-cancel", args=[pk])
    clients = _outsiders(space, "f11-count")
    _refused(clients, "post", cancel)
    _refused(clients, "delete", reverse("stocktake-count-line-delete", args=[pk, line.data["id"]]))
    assert manager.post(cancel, {}, format="json").status_code == 200
    assert manager.post(cancel, {}, format="json").status_code == 409
    assert StocktakeSession.objects.get(pk=pk).status == "cancelled"


def test_manual_reminders_refuse_outsiders_and_a_returned_loan():
    space = _space("f11-remind")
    staff = staff_account(space, "f11-remind-manager", "space_manager")
    loan = make_issued_request(space, staff, [(make_product(space, name="Drill"), 1)])
    url = reverse("hardware_requests:staff-send-reminders", args=[space.pk])
    body = {"request_ids": [loan.pk]}
    _refused(_outsiders(space, "f11-remind"), "post", url, body)
    type(loan).objects.filter(pk=loan.pk).update(status="returned")
    assert authenticated_client(staff).post(url, body, format="json").status_code == 404


def test_a_link_is_not_resent_for_a_request_that_has_none(monkeypatch):
    from apps.hosting_requests import applicant, workflow
    from apps.hosting_requests.models import HostingRequest

    monkeypatch.setattr(applicant, "admin_available", lambda: True)
    root = make_user("f11-resend-root", role=User.Role.SUPERADMIN, is_staff=True)
    row = HostingRequest.objects.create(space_name="F11 resend", applicant_email="f11-resend@example.test",
                                        status=HostingRequest.Status.SUBMITTED)
    with pytest.raises(workflow.HostingRequestConflict):
        workflow.resend_link(root, row.pk)
    manager = staff_account(_space("f11-resend-space"), "f11-resend-manager", "space_manager")
    with pytest.raises(PermissionDenied):
        workflow.resend_link(manager, row.pk)
    assert not AuditLog.objects.filter(action="hosting_request.link_resent").exists()


def test_queueing_a_report_export_is_concealed_from_another_space():
    space = _space("f11-export")
    url = reverse("report-export-job", args=[space.pk, "recently-added"])
    _refused(_outsiders(space, "f11-export"), "post", f"{url}?format=csv")


def test_requoting_a_registration_is_refused_to_outsiders_and_when_cancelled():
    from datetime import timedelta

    from django.utils import timezone

    from apps.events.models import Event, EventRegistration

    space = _space("f11-requote")
    start = timezone.now() + timedelta(days=5)
    event = Event.objects.create(makerspace=space, title="Class", status=Event.Status.PUBLISHED,
                                 starts_at=start, ends_at=start + timedelta(hours=2))
    row = EventRegistration.objects.create(event=event, name="Guest", email="f11-guest@example.test", phone="1",
                                           status=EventRegistration.Status.CANCELLED)
    url = reverse("admin-event-registration-requote", args=[row.pk])
    _refused(_outsiders(space, "f11-requote"), "post", url, {"amount": "1.00"})
    manager = _client(space, "f11-requote-manager", "space_manager")
    assert manager.post(url, {"amount": "1.00"}, format="json").status_code in {400, 409}


def test_a_security_sign_in_link_starts_one_session_only():
    from rest_framework.test import APIClient

    from apps.accounts import security_sign_in_link
    from tests.accounts.login_risk_helpers import ORIGIN, person

    raw = security_sign_in_link.create(person("f11-signin"))
    url = reverse("auth-security-alerts-sign-in")
    first = APIClient().post(url, {"sign_in_token": raw}, format="json", HTTP_ORIGIN=ORIGIN)
    assert first.status_code == 200, first.data
    again = APIClient().post(url, {"sign_in_token": raw}, format="json", HTTP_ORIGIN=ORIGIN)
    assert again.status_code == 400
