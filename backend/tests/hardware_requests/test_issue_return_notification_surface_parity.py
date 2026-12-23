"""Real web/native direct and public commands share source-backed lifecycle confirmations."""
import pytest
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests.models import PublicToolLoan
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.replay_helpers import replay_env  # noqa: F401
from apps.hardware_requests.notifications import notify_request_issued as real_issued, notify_request_returned as real_returned

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_guest_handover]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("surface", ["direct", "public"])
def test_issue_return_and_replay_have_one_confirmation_per_outcome(native, surface, monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, client, actor, product, issue, returned = handout_world(native, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    path = (f"/api/v1/admin/makerspace/{space.pk}/direct-loans" if surface == "direct"
        else f"/api/v1/public/{space.slug}/tools/checkout")
    body = ({"borrower_id": actor.pk, "evidence_id": issue.pk, "qr_payloads": [qr.payload]} if surface == "direct"
        else {"payload": qr.payload, "evidence_id": issue.pk})
    response = client.post(path, body, format="json")
    assert response.status_code == 201, response.data
    loan = PublicToolLoan.objects.get(makerspace=space)
    assert (loan.status, loan.request.status, loan.request.issue_evidence_id) == ("checked_out", "issued", issue.pk)
    intents = NotificationEnvelope.objects.filter(source_kind="hardware.request", source_id=str(loan.request_id))
    assert list(intents.filter(event="issued", audience="requester").values_list("recipient_id", flat=True)) == [actor.pk]
    assert all(source_eligible(row) for row in intents)
    assert {row.context["loan_source"] for row in intents} == {loan.source}
    return_path = (f"/api/v1/admin/direct-loans/{loan.pk}/return" if surface == "direct"
        else f"/api/v1/public/{space.slug}/tools/return")
    body = ({"evidence_id": returned.pk, "notes": "All returned", "qr_payload": qr.payload,
        "resolutions": [{"item_id": item.pk, "returned": 1} for item in loan.request.items.all()]} if surface == "direct"
        else {"payload": qr.payload, "evidence_id": returned.pk, "remark": "All returned"})
    response = client.post(return_path, body, format="json")
    assert response.status_code == 200, response.data
    loan.refresh_from_db(); loan.request.refresh_from_db()
    assert (loan.status, loan.request.status, loan.return_evidence_id) == ("returned", "returned", returned.pk)
    assert list(intents.filter(event="returned", audience="requester").values_list("recipient_id", flat=True)) == [actor.pk]
    assert AuditLog.objects.filter(action="loan.lifecycle_confirmed", target_id=str(loan.request_id)).count() == 2
    before = intents.count()
    if surface == "public":
        from tests.return_helpers import make_return_evidence
        body["evidence_id"] = make_return_evidence(space, actor).pk
    response = client.post(return_path, body, format="json")
    assert response.status_code == 409, response.data
    assert response.data["code"] == "invalid_transition"
    assert intents.count() == before
    assert AuditLog.objects.filter(action="loan.lifecycle_confirmed", target_id=str(loan.request_id)).count() == 2


def test_unuploaded_evidence_creates_no_lifecycle_intent(monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, client, actor, product, issue, _ = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *a: None)
    response = client.post(f"/api/v1/public/{space.slug}/tools/checkout",
        {"payload": qr.payload, "evidence_id": issue.pk}, format="json")
    assert response.status_code == 409, response.data
    assert response.data["code"] == "evidence_not_uploaded"
    assert PublicToolLoan.objects.filter(makerspace=space).count() == 0
    assert NotificationEnvelope.objects.filter(source_kind="hardware.request").count() == 0
    assert AuditLog.objects.filter(action="loan.lifecycle_confirmed").count() == 0


def test_reviewed_kiosk_replay_uses_real_notifiers_once(replay_env, monkeypatch, settings):
    from apps.hardware_requests import notifications
    from apps.evidence.storage import EvidenceValidationResult
    from tests.hardware_requests.replay_helpers import envelope, prepare, execute
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr(notifications, "notify_request_issued", real_issued)
    monkeypatch.setattr(notifications, "notify_request_returned", real_returned)
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *a: EvidenceValidationResult(size=123, content_type="image/jpeg"))
    env = replay_env
    assign = envelope(env)
    assert prepare(env, assign).status_code == 200
    assert execute(env, assign).status_code == 200
    issued = envelope(env, "reviewed_issue", {"request_id": env.request.pk, "remark": "Issued"})
    assert prepare(env, issued).status_code == 200
    first, replay = execute(env, issued), execute(env, issued)
    assert first.status_code == 200, first.data
    assert replay.status_code == 200, replay.data
    assert first.data == replay.data
    env.request.refresh_from_db()
    assert env.request.status == "issued"
    rows = NotificationEnvelope.objects.filter(source_kind="hardware.request", source_id=str(env.request.pk), audience="requester")
    assert list(rows.values_list("recipient_id", "event")) == [(env.request.requester_id, "issued")]
    returned = envelope(env, "reviewed_return", {"request_id": env.request.pk, "box_code": env.box.code,
        "remark": "Returned", "resolutions": [{"item_id": env.request.items.get().pk, "returned": 1}]})
    assert prepare(env, returned).status_code == 200
    first, replay = execute(env, returned), execute(env, returned)
    assert first.status_code == 200, first.data
    assert replay.status_code == 200, replay.data
    env.request.refresh_from_db()
    assert env.request.status == "returned"
    assert set(rows.values_list("recipient_id", "event")) == {(env.request.requester_id, "issued"), (env.request.requester_id, "returned")}


def test_real_confirmed_contact_gets_same_loan_mail_and_no_principal_envelope(monkeypatch, settings):
    from datetime import timedelta
    from django.utils import timezone
    from apps.accounts.models import EmailVerificationChallenge
    from apps.accounts.services_registration import _digest
    from apps.hardware_requests.contact_identity import confirm_contact
    from apps.hardware_requests.contact_verification import email_key
    from apps.hardware_requests.self_checkout_issue import checkout_tool
    from apps.hardware_requests.self_checkout_returns import return_tool
    from apps.integrations.models_email import EmailLog
    from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
    from tests.return_helpers import make_issue_evidence, make_return_evidence
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, _, _, product, _, _ = handout_world(False, monkeypatch)
    space.enabled_modules = [key for key in space.enabled_modules if key not in {"membership", "member_accounts"}]
    space.save(update_fields=["enabled_modules"])
    principal = get_or_create_anonymous_requester(space)
    email = "confirmed-borrower@example.test"
    EmailVerificationChallenge.objects.create(user=principal, email=email_key(space, email), code_digest=_digest("123456"),
        expires_at=timezone.now() + timedelta(minutes=5), last_sent_at=timezone.now())
    proof = {"contact_email": email, "email_code": "123456", "contact_name": "Borrower", "contact_phone": "+15550101010"}
    identity = confirm_contact(space, proof)
    issue, returned = make_issue_evidence(space, principal), make_return_evidence(space, principal)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    loan = checkout_tool(space, principal, qr.payload, evidence_id=issue.pk, contact=identity)
    # The checkout used its code up (decision 2220), so the return is proven with a new one.
    EmailVerificationChallenge.objects.create(user=principal, email=email_key(space, email), code_digest=_digest("123456"),
        expires_at=timezone.now() + timedelta(minutes=5), last_sent_at=timezone.now())
    loan = return_tool(space, principal, qr.payload, evidence_id=returned.pk, remark="Returned",
                       contact=confirm_contact(space, proof))
    assert loan.request.requester_contact_verified is True
    assert loan.request.status == "returned"
    logs = EmailLog.objects.filter(source_kind="hardware.verified_contact", source_id=loan.request_id)
    assert {(log.to_email, log.event) for log in logs} == {(email, "issued"), (email, "returned")}
    assert logs.count() == 2
    assert NotificationEnvelope.objects.filter(recipient=principal).count() == 0


@pytest.mark.parametrize("outcome", ["damaged", "missing"])
def test_direct_issue_closes_with_exact_problem_outcome_once(outcome, monkeypatch, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    response = client.post(f"/api/v1/admin/makerspace/{space.pk}/direct-loans", {"borrower_id": actor.pk,
        "evidence_id": issue.pk, "items": [{"product_id": product.pk, "quantity": 1}]}, format="json")
    assert response.status_code == 201, response.data
    loan = PublicToolLoan.objects.get(makerspace=space)
    response = client.post(f"/api/v1/admin/direct-loans/{loan.pk}/return", {"evidence_id": returned.pk,
        "notes": "Problem documented", "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 0, outcome: 1}]}, format="json")
    assert response.status_code == 200, response.data
    loan.refresh_from_db(); loan.request.refresh_from_db()
    assert loan.request.status == "closed_with_issue"
    assert NotificationEnvelope.objects.filter(source_kind="hardware.request", source_id=str(loan.request_id),
        event="closed_with_issue", recipient=actor, audience="requester").count() == 1


@pytest.mark.django_db(transaction=True)
def test_competing_direct_returns_commit_one_confirmation(monkeypatch, settings):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections
    from rest_framework.test import APIClient
    from tests.return_helpers import make_return_evidence
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    response = client.post(f"/api/v1/admin/makerspace/{space.pk}/direct-loans", {"borrower_id": actor.pk,
        "evidence_id": issue.pk, "items": [{"product_id": product.pk, "quantity": 1}]}, format="json")
    assert response.status_code == 201, response.data
    loan = PublicToolLoan.objects.get(makerspace=space)
    other_photo = make_return_evidence(space, actor)
    barrier = Barrier(2)
    def return_one(photo_id):
        close_old_connections()
        try:
            session = APIClient()
            session.force_authenticate(actor)
            barrier.wait(timeout=10)
            response = session.post(f"/api/v1/admin/direct-loans/{loan.pk}/return", {"evidence_id": photo_id,
                "notes": "Returned", "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 1}]}, format="json")
            return response.status_code, response.data.get("code")
        finally:
            close_old_connections()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(return_one, [returned.pk, other_photo.pk]))
    assert sorted(results, key=lambda item: item[0]) == [(200, None), (409, "invalid_transition")]
    assert NotificationEnvelope.objects.filter(source_kind="hardware.request", source_id=str(loan.request_id),
        event="returned", recipient=actor, audience="requester").count() == 1
