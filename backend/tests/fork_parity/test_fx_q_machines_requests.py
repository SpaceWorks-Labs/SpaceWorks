"""Regressions for the machine and loan lifecycle sweep."""

import csv
import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.hardware_requests import loan_charges_return, workflow
from apps.hardware_requests.models import HardwareRequest, ReplayCommand
from apps.hardware_requests.models_loans import LoanWaitlistEntry
from apps.hardware_requests.request_lifecycle import expire_due_requests, expire_request
from apps.hardware_requests.waitlist import lapse_due_offers
from apps.machines import job_sweeps, service_workflow_review, sessions_billing, sessions_service, sessions_state, supervised
from apps.machines.access_grants import MachineAccessRefused, require_type_access
from apps.machines.access_grants_services import grant_access
from apps.machines.models import Machine, MachineAccessGrant, MachineServiceRequest, MachineSession, SupervisedSession
from apps.machines.service_workflow_batch import complete_batch, start_batch
from apps.machines.sessions_rules import SessionRefused
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.operations.cloud_jobs import bounded
from apps.payments.models import MakerspacePaymentSettings, Payment
from tests.cloud.jobs.test_integration_closure import context
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.hardware_requests.replay_helpers import envelope, execute, prepare, replay_env  # noqa: F401
from tests.hardware_requests.test_loan_payments import accepted_loan
from tests.machines.eta_helpers import approved, interleave, job, world
from tests.machines.session_helpers import features, session_world
from tests.payments.pricing.helpers import pricing_space, rate, switch
from tests.return_helpers import authenticated_client, make_accepted_request, make_product, make_user

pytestmark = pytest.mark.django_db


def machine_job(w, **fields):
    return MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.staff,
                                                title="Test job", **fields)


def approved_priced_job(world, minutes):
    submitted = job(world)
    quote = service_workflow_review.send_quote(submitted, world.staff, estimated_minutes=minutes)
    accepted = service_workflow_review.approve_quote(quote, submitted.member, digest=quote.quote_digest)
    assert accepted.status == MachineServiceRequest.Status.ACCEPTED
    return accepted


def charge(space, actor, subject, row, *, status="pending", currency="usd", amount="12.00", payer=None):
    return Payment.objects.create(makerspace=space, subject_type=subject, subject_id=row.pk, status=status,
                                  amount=amount, currency=currency, created_by=actor, member=payer or actor,
                                  provider=Payment.Provider.UNCLAIMED)


@pytest.mark.django_db(transaction=True)
def test_m02_cloud_quote_expiry_and_prepaid_promotion_use_distinct_pages():
    w = world("fx-q-sweeps")
    features(w.space, ("machines.job_requests", "charges.enabled", "charges.machines"))
    now = timezone.now()
    expired = machine_job(w, status="quoted", quote_expires_at=now - timedelta(hours=1))
    paid = machine_job(w, status="quoted", quote_approved_at=now, prepay=True)
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, paid, status="paid_offline")

    with bounded.scope(context(limit=100)):
        counts = job_sweeps.run_job_flow_sweep(now=now)
    expired.refresh_from_db()
    paid.refresh_from_db()
    assert (counts["quote_expired"], counts["prepaid_queued"]) == (1, 1)
    assert (expired.status, paid.status) == ("cancelled", "accepted")


def test_m03_unpaid_prepaid_quotes_do_not_starve_settled_jobs(monkeypatch):
    w = world("fx-q-prepaid")
    features(w.space, ("machines.job_requests", "charges.enabled", "charges.machines"))
    monkeypatch.setattr(job_sweeps, "LIMIT", 1)
    now = timezone.now()
    unpaid = machine_job(w, status="quoted", quote_approved_at=now - timedelta(days=8),
                         quote_expires_at=now - timedelta(days=1), prepay=True)
    pending = charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, unpaid)
    paid = machine_job(w, status="quoted", quote_approved_at=now, prepay=True)
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, paid, status="paid_offline")

    counts = job_sweeps.run_job_flow_sweep(now=now)
    pending.refresh_from_db()
    unpaid.refresh_from_db()
    paid.refresh_from_db()
    assert (counts["prepaid_queued"], counts["prepaid_expired"]) == (1, 1)
    assert (paid.status, unpaid.status, pending.status) == ("accepted", "cancelled", "canceled")


def test_m04_charge_failure_is_audited_visible_and_recoverable(monkeypatch):
    from apps.machines.sessions_sweep import run_session_sweep

    w = session_world("fx-q-session-charge")
    session = sessions_service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    with monkeypatch.context() as broken:
        broken.setattr("apps.payments.pricing.charging.raise_priced", Mock(side_effect=RuntimeError("ledger down")))
        closed = sessions_service.stop(session, actor=w.member, reason="member",
                                       at=session.started_at + timedelta(minutes=10))

    failure = AuditLog.objects.get(makerspace=w.space, action="machine_session.charge_failed", target_id=str(session.pk))
    assert failure.meta["minutes"] == 10
    assert failure.meta["start_digest"] == session.quote_digest
    assert sessions_state.charge_state(closed) == "failed"
    now = timezone.now() + timedelta(minutes=16)
    run_session_sweep(now=now)
    run_session_sweep(now=now)
    payment = sessions_billing.payment_for(closed)
    assert (payment.status, payment.amount, sessions_state.charge_state(closed, payment)) == (
        "pending", Decimal("60.00"), "raised",
    )
    assert AuditLog.objects.filter(action="machine_session.charge_raised", target_id=str(session.pk)).count() == 1


def test_m05_reprint_key_replays_the_same_child_and_refuses_changed_intent():
    w = world("fx-q-reprint")
    job = machine_job(w, status="failed")
    second_job = machine_job(w, status="failed")
    client = authenticated_client(w.staff)
    url = reverse("admin-machine-service-request-reprint", args=[job.pk])
    first = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="reprint-1")
    again = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="reprint-1")
    changed = client.post(reverse("admin-machine-service-request-reprint", args=[second_job.pk]), {},
                          format="json", HTTP_IDEMPOTENCY_KEY="reprint-1")
    duplicate = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="reprint-2")

    assert (first.status_code, again.status_code) == (200, 200)
    assert first.data["id"] == again.data["id"]
    assert (changed.status_code, changed.data["code"]) == (409, "idempotency_key_reused")
    assert (duplicate.status_code, duplicate.data["code"]) == (409, "service_invalid_transition")
    assert list(MachineServiceRequest.objects.filter(reprint_of=job).values_list("pk", flat=True)) == [first.data["id"]]


def test_m05_reprint_refuses_an_inactive_queue():
    w = world("fx-q-reprint-inactive")
    job = machine_job(w, status="failed")
    w.queue.is_active = False
    w.queue.save(update_fields=["is_active"])

    response = authenticated_client(w.staff).post(reverse("admin-machine-service-request-reprint", args=[job.pk]),
                                                  {}, format="json")
    assert (response.status_code, response.data["code"]) == (409, "service_machine_unavailable")
    assert not MachineServiceRequest.objects.filter(reprint_of=job).exists()


@pytest.mark.parametrize("total,count,expected", [(10, 3, [4, 3, 3]), (4, 5, [1, 1, 1, 1, 0])])
def test_m06_batch_allocates_the_whole_run_without_discarding_remainders(total, count, expected):
    w = world("fx-q-split")
    features(w.space, ("machines.job_requests", "machines.batch_start", "charges.enabled", "charges.machines", "charges.pricing"))
    rate(w.space, "machines", time=("120.00", {"minimum": 15}))
    jobs = [approved_priced_job(w, 5) for _ in range(count)]
    batch, _ = start_batch(jobs, w.staff, machine_id=w.machines[0].pk)

    completed = complete_batch(batch, w.staff, actual_minutes=total)
    assert [job.actual_minutes for job in completed] == expected
    assert Payment.objects.filter(makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                                  subject_id__in=[job.pk for job in jobs]).count() == sum(minutes > 0 for minutes in expected)


def test_m07_batch_rejects_malformed_plans_and_splits_before_any_change():
    w = world("fx-q-malformed-batch")
    features(w.space, ("machines.job_requests", "machines.batch_start"))
    jobs = [approved(w, 5, created=0) for _ in range(2)]
    client = authenticated_client(w.staff)
    start = reverse("admin-machine-job-batch-start", args=[w.space.pk])
    batch_input = {"job_ids": [job.pk for job in jobs], "machine_id": w.machines[0].pk}
    bad_plan = client.post(start, {**batch_input, "plans": {str(jobs[0].pk): {"batch": 4}}}, format="json")
    assert (bad_plan.status_code, bad_plan.data["plans"][str(jobs[0].pk)]["batch"].code) == (400, "invalid")
    batch, _ = start_batch(jobs, w.staff, machine_id=w.machines[0].pk)
    url = reverse("admin-machine-job-batch-complete", args=[batch.pk])
    bad_id = client.post(url, {"actual_minutes": 1, "splits": {"minutes": {"x": 1}}}, format="json")
    assert (bad_id.status_code, bad_id.data["splits"]["minutes"][0].code) == (400, "invalid")
    bad_total = client.post(url, {"actual_minutes": 1, "splits": {"minutes": {str(job.pk): 1 for job in jobs}}}, format="json")
    assert (bad_total.status_code, bad_total.data["splits"]["minutes"].code) == (400, "invalid")
    assert batch.jobs.filter(status="in_progress").count() == 2


def test_m08_amf_requires_an_amf_document_and_downloads_as_attachment(monkeypatch):
    from apps.machines import storage

    data = b'<?xml version="1.0"?><html/>'
    client = SimpleNamespace(get_object=lambda **_: {"Body": BytesIO(data), "ContentType": "text/xml"},
                             generate_presigned_url=Mock(return_value="signed"))
    monkeypatch.setattr(storage, "object_size", lambda _key: len(data))
    monkeypatch.setattr(storage, "_client", lambda: client)
    monkeypatch.setattr(storage, "_public_client", lambda: client)
    key = "documents/random.amf"
    with pytest.raises(ValidationError) as error:
        storage.validate_machine_object(key)
    assert (error.value.status_code, error.value.get_codes()["object_key"]) == (400, "invalid_document")
    data = b'<?xml version="1.0"?><amf unit="millimeter"/>'
    assert storage.validate_machine_object(key).size == len(data)
    assert storage.presigned_get_url(key, filename="Part.amf") == "signed"
    params = client.generate_presigned_url.call_args.kwargs["Params"]
    assert params["ResponseContentDisposition"] == 'attachment; filename="Part.amf"'
    assert params["ResponseContentType"] == "application/octet-stream"


def test_m09_positive_subminute_session_bills_the_frozen_minimum():
    w = session_world("fx-q-subminute", increment=1, minimum=15)
    session = sessions_service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    closed = sessions_service.stop(session, actor=w.member, reason="member",
                                   at=session.started_at + timedelta(seconds=20))
    payment = sessions_billing.payment_for(session)
    assert (closed.duration_minutes, payment.amount, payment.status) == (1, Decimal("30.00"), "pending")
    assert payment.pricing_snapshot["lines"][0]["detail"]["billed_minutes"] == 15


@pytest.mark.django_db(transaction=True)
def test_m10_supervised_open_serializes_with_member_start():
    w = session_world("fx-q-supervised")
    features(w.space, ("machines.supervised_sessions",))
    machine = w.machines[0]
    opened, refusal = interleave(lambda: supervised.open_session(machine, w.staff),
                                 lambda: sessions_service.start(machine, w.member, actor=w.member, source="member_qr"))
    assert isinstance(opened, SupervisedSession)
    assert isinstance(refusal, SessionRefused)
    assert (refusal.status_code, refusal.code) == (409, "machine_in_use")
    assert SupervisedSession.objects.filter(machine=machine).count() == 1
    assert not MachineSession.objects.filter(machine=machine).exists()


def test_m11_printer_payments_have_distinct_currency_buckets():
    from apps.machines.service_reports import build_printer_service_report

    w = world("fx-q-currencies", printing=True)
    fields = {"status": "completed", "assigned_machine": w.machines[0], "actual_minutes": 12}
    usd, eur = machine_job(w, **fields), machine_job(w, **fields)
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, usd, amount="12.00")
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, eur,
           status="paid_offline", currency="eur", amount="8.00")
    row, = build_printer_service_report(w.space.pk).records
    assert row["completed_hours"] == 0.4
    assert row["payment_due"] is None and row["payment_paid"] is None
    assert row["payments_by_currency"] == {
        "usd": {"due": Decimal("12.00"), "paid": Decimal("0.00")},
        "eur": {"due": Decimal("0.00"), "paid": Decimal("8.00")},
    }


def test_m12_audit_keeps_old_and_new_grant_expiry_and_type_defaults():
    from apps.machines.type_setup import update

    w = session_world("fx-q-mach-audit")
    old = timezone.now() + timedelta(days=1)
    new = old + timedelta(days=1)
    grant = grant_access(w.staff, w.space, w.member, machine=w.machines[0], expires_at=old)
    grant_access(w.staff, w.space, w.member, machine=w.machines[0], expires_at=new)
    log = AuditLog.objects.get(action="machine_access.renewed", target_id=str(grant.pk))
    assert (log.meta["before"], log.meta["after"]) == ({"expires_at": old.isoformat()}, {"expires_at": new.isoformat()})
    update(w.staff, w.space, w.kind, {"booking_slot_minutes": 20})
    update(w.staff, w.space, w.kind, {"booking_slot_minutes": 30})
    log = AuditLog.objects.filter(action="machine_type_setup.updated", target_id=str(w.kind.pk)).latest("pk")
    assert (log.meta["before"], log.meta["after"]) == ({"booking_slot_minutes": 20}, {"booking_slot_minutes": 30})


def test_m13_retired_machine_grant_does_not_open_type_when_active_machines_remain():
    w = session_world("fx-q-retired")
    Machine.objects.filter(pk__in=[machine.pk for machine in w.machines]).update(open_to_all_members=False)
    MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine=w.machines[0], granted_by=w.staff)
    require_type_access(w.member, w.space, w.kind)
    Machine.objects.filter(pk=w.machines[0].pk).update(is_active=False)

    with pytest.raises(MachineAccessRefused) as error:
        require_type_access(w.member, w.space, w.kind)
    assert (error.value.status_code, error.value.detail["code"]) == (403, "no_machine_access")


@pytest.mark.parametrize("close_status", ["cancelled", "expired"])
def test_h01_closing_pickup_voids_an_unpaid_issue_gate_deposit(close_status, django_capture_on_commit_callbacks):
    space, staff = pricing_space("fx-q-pickup-deposit", "loans.pickup_windows", loan_deposit_blocks_issue=True,
                                 loan_deposit_mode=MakerspacePaymentSettings.LoanDepositMode.FIXED,
                                 loan_deposit_amount=Decimal("5.00"))
    rate(space, "loans", deposit="5.00")
    loan = accepted_loan(space, staff)
    loan.pickup_until = timezone.now() - timedelta(minutes=1)
    loan.save(update_fields=["pickup_until"])
    response = authenticated_client(staff).post(f"/api/v1/admin/requests/{loan.pk}/issue",
                                                {"evidence_id": 999999, "remark": "At desk"}, format="json")
    assert (response.status_code, response.data["code"]) == (409, "deposit_required")
    payment = Payment.objects.get(makerspace=space, subject_type="loan_deposit", subject_id=loan.pk)
    assert (payment.status, payment.provider) == ("pending", "unclaimed")

    with django_capture_on_commit_callbacks(execute=True):
        if close_status == "cancelled":
            workflow.cancel_request(staff, loan, by_owner=False)
        else:
            assert expire_request(loan) is not None
    loan.refresh_from_db()
    payment.refresh_from_db()
    assert (loan.status, payment.status) == (close_status, "canceled")
    assert AuditLog.objects.filter(makerspace=space, target_id=str(payment.pk), action="payment.canceled").count() == 1


def test_h02_late_fee_failure_is_audited_and_does_not_hold_the_pending_deposit(monkeypatch):
    space, actor = pricing_space("fx-q-failed-close")
    loan = HardwareRequest.objects.create(makerspace=space, requester=actor, status="returned", closed_at=timezone.now())
    payment = charge(space, actor, Payment.SubjectType.LOAN_DEPOSIT, loan)
    monkeypatch.setattr(loan_charges_return, "raise_late_fee", Mock(side_effect=RuntimeError("pricing error")))

    loan_charges_return.on_request_closed(loan.pk, actor)
    log = AuditLog.objects.get(makerspace=space, action="loan.close_charges_failed", target_id=str(loan.pk))
    assert log.meta == {"request_id": loan.pk, "subject_type": "loan_late_fee", "stage": "return"}
    payment.refresh_from_db()
    assert payment.status == "canceled"


def test_h03_kiosk_guest_pass_refusal_is_a_terminal_command(replay_env, monkeypatch):
    env = replay_env
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *_: object())
    monkeypatch.setattr("apps.hardware_requests.handover_workflow.guest_lending.guest_issue_gate",
                        Mock(side_effect=GuestPassError("guest_pass_required", "Localized refusal", status_code=403)))
    command = envelope(env, "reviewed_issue", {"request_id": env.request.pk})
    assert prepare(env, command).status_code == 200

    rejected = execute(env, command)
    assert (rejected.status_code, rejected.data["code"]) == (403, "guest_pass_required")
    row = ReplayCommand.objects.get(client_command_id=command["client_command_id"])
    assert (row.state, row.failure_code) == ("failed", "guest_pass_required")


def test_h04_disabled_waitlist_releases_offers_and_stops_refusing_renewals():
    space, _, _, product, loan, _, client = setup_loan("fx-q-off-waitlist")
    switch(space, "loans.waitlist")
    now = timezone.now()
    entry = LoanWaitlistEntry.objects.create(makerspace=space, product=product, user=make_user("fx-q-waiter"),
                                             quantity=1, status="offered", held_quantity=1, offered_at=now,
                                             offer_expires_at=now + timedelta(hours=1))
    product.available_quantity -= 1
    product.reserved_quantity += 1
    product.save(update_fields=["available_quantity", "reserved_quantity"])
    url = f"/api/v1/member/makerspaces/{space.pk}/loans/{loan.pk}/renew"
    refusal = client.post(url, {}, format="json")
    assert (refusal.status_code, refusal.data["code"]) == (400, "request_waiting")

    switch(space, "loans.waitlist", on=False)
    renewed = client.post(url, {}, format="json")
    assert (renewed.status_code, renewed.data["renewal_count"]) == (200, 1)
    assert lapse_due_offers(now=now) == 1
    entry.refresh_from_db()
    product.refresh_from_db()
    assert (entry.status, entry.held_quantity, product.reserved_quantity) == ("lapsed", 0, 0)


def test_h05_renewal_retry_returns_the_same_due_at_and_spends_one_renewal():
    space, _, _, _, loan, _, client = setup_loan("fx-q-renew-retry")
    url = f"/api/v1/member/makerspaces/{space.pk}/loans/{loan.pk}/renew"
    first = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="renew-1")
    second = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="renew-1")
    assert (first.status_code, second.status_code) == (200, 200)
    assert first.data == second.data
    loan.refresh_from_db()
    assert loan.renewal_count == 1
    assert AuditLog.objects.filter(makerspace=space, action="request.renewed", target_id=str(loan.pk)).count() == 1


def test_h06_member_request_retries_create_one_request_and_replay_the_token():
    from tests.hardware_requests.test_account_only_loan_depth import account_only_space

    space = account_only_space("fx-q-submit-retry")
    actor = make_user("fx-q-requester")
    product = make_product(space)
    client = authenticated_client(actor)
    url = reverse("hardware_requests:request-submit", kwargs={"makerspace_slug": space.slug})
    body = {"items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "Bench work"}
    first = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="submit-1")
    second = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="submit-1")
    changed = client.post(url, {**body, "requested_for": "Changed"}, format="json", HTTP_IDEMPOTENCY_KEY="submit-1")
    assert (first.status_code, second.status_code, changed.status_code) == (201, 201, 409)
    assert (first.data["public_token"], changed.data["code"]) == (second.data["public_token"], "idempotency_key_reused")
    assert HardwareRequest.objects.filter(makerspace=space, requester=actor).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="request.submitted").count() == 1


def test_h07_loan_charge_audits_include_currency_amount_and_billable_units():
    from apps.hardware_requests.loan_charges_issue import on_request_issued
    from tests.return_helpers import make_issued_request

    space, staff = pricing_space("fx-q-loan-audit", loan_deposit_mode=MakerspacePaymentSettings.LoanDepositMode.FIXED)
    rate(space, "loans", deposit="5.00", rental_per_day="3.00", late_per_day="2.00")
    loan = make_issued_request(space, staff, [(make_product(space), 2)])
    now = timezone.now()
    loan.issued_at = now - timedelta(days=3)
    loan.return_due_at = now - timedelta(days=2)
    loan.save(update_fields=["issued_at", "return_due_at"])
    on_request_issued(loan.pk, staff)
    loan_charges_return.raise_late_fee(loan, staff, now)

    for action, field, payment_type in (("deposit_raised", "units", "loan_deposit"),
                                        ("rental_raised", "units", "loan_rental"),
                                        ("late_fee_raised", "days_late", "loan_late_fee")):
        event = AuditLog.objects.get(makerspace=space, action=f"loan.{action}", target_id=str(loan.pk))
        payment = Payment.objects.get(makerspace=space, subject_type=payment_type, subject_id=loan.pk)
        assert (Decimal(event.meta["amount"]), event.meta["currency"]) == (payment.amount, payment.currency)
        assert event.meta[field]


def test_h08_pickup_expiry_pages_past_failed_reservation():
    space, staff = pricing_space("fx-q-pickup-starvation", "loans.pickup_windows")
    now = timezone.now()
    bad = make_accepted_request(space, make_product(space), 1)
    good = accepted_loan(space, staff)
    for loan, minutes_ago in ((bad, 2), (good, 1)):
        loan.pickup_until = now - timedelta(minutes=minutes_ago)
        loan.save(update_fields=["pickup_until"])

    assert expire_due_requests(now=now, limit=1) == {"expired": 1, "skipped": 1, "lapsed": 0}
    bad.refresh_from_db()
    good.refresh_from_db()
    assert (bad.status, good.status) == ("accepted", "expired")


def test_h08_waitlist_lapse_pages_past_failed_hold():
    space, _ = pricing_space("fx-q-waitlist-starvation", "loans.waitlist")
    now = timezone.now()
    entries = []
    for reserved, minutes_ago in ((0, 2), (1, 1)):
        product = make_product(space, reserved_quantity=reserved, available_quantity=10 - reserved)
        entries.append(LoanWaitlistEntry.objects.create(
            makerspace=space, product=product, user=make_user(f"fx-q-wait-{reserved}"), quantity=1,
            held_quantity=1, status="offered", offer_expires_at=now - timedelta(minutes=minutes_ago),
        ))

    assert lapse_due_offers(now=now, limit=1) == 1
    for entry in entries:
        entry.refresh_from_db()
    assert [entry.status for entry in entries] == ["offered", "lapsed"]


def test_h09_own_reviewed_loan_stays_visible_while_lending_is_off():
    space, _, _, _, loan, _, client = setup_loan("fx-q-history-off", linked=False)
    switch(space, "loans.enabled", on=False)
    url = f"/api/v1/member/makerspaces/{space.pk}/borrowing-history"
    current = client.get(url, {"period": "current"})
    past = client.get(url, {"period": "history"})
    assert current.status_code == 200
    assert [row["id"] for row in current.data["results"]] == [loan.pk]
    assert (past.status_code, past.data["code"]) == (404, "module_disabled")


def test_m01_staff_cannot_disable_live_or_held_sessions():
    w = session_world("fx-q-sessions-switch", billing=False)
    session = sessions_service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    client = authenticated_client(w.staff)
    url = reverse("admin-makerspace", args=[w.space.pk])
    payload = {"enabled_features": [key for key in w.space.enabled_features if key != "machines.sessions"]}

    live = client.patch(url, payload, format="json")
    assert (live.status_code, live.data["code"]) == (409, "machine_sessions_open")
    held = sessions_service.stop(session, actor=None, reason="max_length", minutes=5)
    assert sessions_state.needs_review(held)
    refused = client.patch(url, payload, format="json")
    assert (refused.status_code, refused.data["code"]) == (409, "machine_sessions_open")
    w.space.refresh_from_db()
    assert "machines.sessions" in w.space.enabled_features

    sessions_service.confirm(held, actor=w.staff)
    assert client.patch(url, payload, format="json").status_code == 200
    w.space.refresh_from_db()
    assert "machines.sessions" not in w.space.enabled_features


@pytest.mark.django_db(transaction=True)
def test_m01_switch_off_serializes_with_a_committing_session_start():
    w = session_world("fx-q-session-switch-race", billing=False)
    url = reverse("admin-makerspace", args=[w.space.pk])
    payload = {"enabled_features": [key for key in w.space.enabled_features if key != "machines.sessions"]}

    def disable():
        return authenticated_client(w.staff).patch(url, payload, format="json")

    started, refused = interleave(
        lambda: sessions_service.start(w.machines[0], w.member, actor=w.member, source="member_qr"), disable,
    )
    assert isinstance(started, MachineSession)
    assert (refused.status_code, refused.data["code"]) == (409, "machine_sessions_open")
    assert MachineSession.objects.filter(pk=started.pk, ended_at__isnull=True).exists()


@pytest.mark.django_db(transaction=True)
def test_m02_membership_sweep_resumes_after_failed_expiry_and_runs_settlement(monkeypatch):
    from apps.makerspaces import membership_admission_payments as admission_payments
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.membership_services import request_membership
    from apps.makerspaces.models import MembershipPlan, MembershipRequest
    from tests.makerspaces.test_membership_admission_api import person, setup_space

    space, staff = setup_space("fx-q-admission-pages")
    plan = MembershipPlan.objects.create(makerspace=space, name="Paid", interval="monthly", amount=10)
    update_settings(staff, space, {"join_mode": "open", "payment_timing": "before_activation", "default_plan": plan})
    older, newer, paid = [MembershipRequest.objects.get(pk=request_membership(person(name), space)["request_id"])
                          for name in ("fx-q-expiry-first", "fx-q-expiry-second", "fx-q-settled")]
    now = timezone.now()
    # Old enough that the time to pay and the week after it are over (decision 2333).
    MembershipRequest.objects.filter(pk__in=[older.pk, newer.pk]).update(expires_at=now - timedelta(days=8))
    Payment.objects.filter(pk__in=[older.admission_payment_id, newer.admission_payment_id]).update(
        created_at=now - timedelta(days=60), due_at=now - timedelta(days=60))
    Payment.objects.filter(pk=paid.admission_payment_id).update(status=Payment.Status.PAID_ONLINE)
    real_close = admission_payments.close_admission

    def close(actor, row, state):
        if row.pk == older.pk:
            raise RuntimeError("temporary expiry failure")
        return real_close(actor, row, state)

    def sweep():
        return admission_payments.sweep_admissions(now=now)

    with monkeypatch.context() as stalled:
        stalled.setattr(admission_payments, "close_admission", close)
        first = bounded.invoke(context(limit=1), sweep)
        assert not first.complete and first.processed == 1
        resumed = bounded.invoke(context(first.checkpoint, limit=10), sweep)
        assert resumed.complete
    for row in (older, newer, paid):
        row.refresh_from_db()
    assert (older.state, newer.state, paid.state) == ("awaiting_payment", "expired", "active")
    assert newer.admission_payment.status == Payment.Status.CANCELED
    assert bounded.invoke(context(limit=10), sweep).complete
    older.refresh_from_db()
    assert older.state == "expired"


@pytest.mark.parametrize("rail,handle_field,close_method", [
    ("checkout", "stripe_checkout_session_id", "expire_checkout_session"),
    ("native_payment_intent", "stripe_payment_intent_id", "cancel_payment_intent"),
])
def test_m03_quote_expiry_waits_for_provider_closure_and_audits_retry(monkeypatch, rail, handle_field, close_method):
    from apps.payments import reconciliation_rail

    w = world("fx-q-quote-checkout")
    features(w.space, ("machines.job_requests", "charges.enabled", "charges.machines"))
    now = timezone.now()
    job = machine_job(w, status="quoted", prepay=True, quote_approved_at=now - timedelta(days=2),
                      quote_expires_at=now - timedelta(days=1))
    handle = f"test_{rail}"
    payment = Payment.objects.create(makerspace=w.space, created_by=w.staff, member=w.staff, amount=10,
                                     currency="usd", subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                                     subject_id=job.pk, provider=Payment.Provider.STRIPE, online_rail=rail,
                                     **{handle_field: handle})
    other = machine_job(w, status="quoted", prepay=True, quote_approved_at=job.quote_approved_at,
                        quote_expires_at=job.quote_expires_at)
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, other)
    source = object()
    close = Mock(side_effect=[False, True])
    monkeypatch.setattr(job_sweeps, "LIMIT", 1)
    monkeypatch.setattr(reconciliation_rail, "source_for_payment", lambda _: source)
    monkeypatch.setattr(reconciliation_rail.stripe_client, close_method, close)

    assert job_sweeps.run_job_flow_sweep(now=now)["prepaid_expired"] == 0
    job.refresh_from_db()
    payment.refresh_from_db()
    assert (job.status, payment.status, payment.stripe_checkout_session_expired_at) == ("quoted", "pending", None)
    failure = AuditLog.objects.get(makerspace=w.space, action="machine_service.quote_checkout_close_failed")
    assert (failure.target_id, failure.meta["payment_id"]) == (str(job.pk), payment.pk)

    assert job_sweeps.run_job_flow_sweep(now=now)["prepaid_expired"] == 1
    other.refresh_from_db()
    assert other.status == "cancelled"
    assert close.call_count == 1
    assert job_sweeps.run_job_flow_sweep(now=now)["prepaid_expired"] == 1
    job.refresh_from_db()
    payment.refresh_from_db()
    assert (job.status, payment.status, getattr(payment, handle_field)) == ("cancelled", "canceled", handle)
    assert close.call_count == 2
    close.assert_called_with(source, handle)
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.quote_expired").count() == 2


def test_m06_short_weighted_run_bills_as_many_jobs_as_possible_and_refuses_zero_override():
    w = world("fx-q-weighted-batch")
    features(w.space, ("machines.job_requests", "machines.batch_start", "charges.enabled", "charges.machines", "charges.pricing"))
    rate(w.space, "machines", time=("120.00", {"minimum": 15}))
    jobs = [approved_priced_job(w, estimate) for estimate in (100, 3, 2, 1)]
    batch, _ = start_batch(jobs, w.staff, machine_id=w.machines[0].pk)
    url = reverse("admin-machine-job-batch-complete", args=[batch.pk])
    client = authenticated_client(w.staff)
    override = {str(job.pk): 4 if index == 0 else 0 for index, job in enumerate(jobs)}
    refused = client.post(url, {"actual_minutes": 4, "splits": {"minutes": override}}, format="json")
    assert (refused.status_code, refused.data["splits"]["minutes"].code) == (400, "invalid")
    fractional = dict(zip((job.pk for job in jobs), (Decimal("1.5"), Decimal("2.5"), 1, 1), strict=True))
    with pytest.raises(ValidationError) as split:
        complete_batch(batch, w.staff, actual_minutes=6, splits={"minutes": fractional})
    assert (split.value.status_code, split.value.detail["splits"]["minutes"].code) == (400, "invalid")
    assert batch.jobs.filter(status="in_progress").count() == 4
    assert complete_batch(batch, w.staff, actual_minutes=2)
    assert list(batch.jobs.order_by("pk").values_list("actual_minutes", flat=True)) == [1, 1, 0, 0]
    assert set(Payment.objects.filter(makerspace=w.space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST)
               .values_list("subject_id", flat=True)) == {jobs[0].pk, jobs[1].pk}


@pytest.mark.parametrize("format_name", ["csv", "xlsx"])
def test_m11_generic_printer_exports_include_currency_buckets(format_name):
    from openpyxl import load_workbook

    w = world("fx-q-printer-export", printing=True)
    fields = {"status": "completed", "assigned_machine": w.machines[0], "actual_minutes": 12}
    usd, eur = machine_job(w, **fields), machine_job(w, **fields)
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, usd, amount="12.00")
    charge(w.space, w.staff, Payment.SubjectType.MACHINE_SERVICE_REQUEST, eur,
           status="paid_offline", currency="eur", amount="8.00")
    response = authenticated_client(w.staff).get(
        f"/api/v1/admin/makerspace/{w.space.pk}/reports/printer-service/export?format={format_name}",
    )
    assert response.status_code == 200
    if format_name == "csv":
        provenance, *data = response.content.decode().splitlines()
        assert "report_version=2" in provenance
        header, row = csv.reader(data)
    else:
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            header, row = workbook["Report"].values
            assert dict(workbook["Provenance"].values)["report_version"] == "2"
        finally:
            workbook.close()
    assert "payment_currency" in header
    assert json.loads(row[header.index("payments_by_currency")]) == {
        "usd": {"due": "12.00", "paid": "0.00"}, "eur": {"due": "0.00", "paid": "8.00"},
    }


@pytest.mark.parametrize("close_status", ["cancelled", "expired"])
def test_h01_paid_pickup_deposit_is_assessed_once_and_cash_release_is_replayable(
    close_status, django_capture_on_commit_callbacks,
):
    from apps.payments.models import Refund
    from apps.payments.reconciliation import mark_offline
    from tests.return_helpers import settlement_details

    space, staff = pricing_space("fx-q-paid-pickup", "loans.pickup_windows", loan_deposit_blocks_issue=True,
                                 loan_deposit_mode=MakerspacePaymentSettings.LoanDepositMode.FIXED,
                                 loan_deposit_amount=Decimal("5.00"))
    rate(space, "loans", deposit="5.00")
    loan = accepted_loan(space, staff)
    loan.pickup_until = timezone.now() - timedelta(minutes=1)
    loan.save(update_fields=["pickup_until"])
    client = authenticated_client(staff)
    blocked = client.post(f"/api/v1/admin/requests/{loan.pk}/issue",
                          {"evidence_id": 999999, "remark": "At the desk"}, format="json")
    assert (blocked.status_code, blocked.data["code"]) == (409, "deposit_required")
    payment = Payment.objects.get(makerspace=space, subject_type=Payment.SubjectType.LOAN_DEPOSIT, subject_id=loan.pk)
    mark_offline(payment, staff, settlement_details())
    url = reverse("payment-deposit-release", args=[space.pk, payment.pk])
    receipt = {"amount": "5.00", "reason": "Pickup closed", "receipt": {
        "method": "cash", "reference": "slip-5", "refunded_at": timezone.now().isoformat(),
    }}
    early = client.post(url, receipt, format="json")
    assert (early.status_code, early.data["code"]) == (400, "deposit_not_returned")

    with django_capture_on_commit_callbacks(execute=True):
        if close_status == "cancelled":
            workflow.cancel_request(staff, loan, by_owner=False)
        else:
            assert expire_request(loan) is not None
    loan.refresh_from_db()
    loan_charges_return.void_uncollected_deposit(loan, staff, stage="pickup_close")
    assert loan.status == close_status
    case = payment.refund_cases.get()
    assert (case.status, case.reason_code, case.due_amount) == ("open", "loan_not_collected", Decimal("5.00"))
    assert not Refund.objects.filter(payment=payment).exists()
    assert AuditLog.objects.filter(makerspace=space, action="payment.refund_case_opened",
                                   target_id=str(payment.pk), meta__case_id=case.pk).count() == 1
    for _ in range(2):
        release = client.post(url, receipt, format="json", HTTP_IDEMPOTENCY_KEY="pickup-deposit-5")
        assert release.status_code == 200
        assert Decimal(release.data["refunded_amount"]) == Decimal("5.00")
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PAID_OFFLINE
    assert Refund.objects.filter(payment=payment, status="succeeded", reference="slip-5").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="payment.refund_recorded", target_id=str(payment.pk)).count() == 1


def test_h01_pickup_recovery_assesses_a_missed_online_deposit_with_charge_tracking_off(
    django_capture_on_commit_callbacks,
):
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges

    space, staff = pricing_space("fx-q-deposit-recovery")
    loan = accepted_loan(space, staff)
    payment = charge(space, staff, Payment.SubjectType.LOAN_DEPOSIT, loan, status=Payment.Status.PAID_ONLINE)
    with django_capture_on_commit_callbacks(execute=False):
        workflow.cancel_request(staff, loan, by_owner=False)
    switch(space, "charges.enabled", on=False)
    assert not payment.refund_cases.exists()
    assert sweep_missing_loan_charges(makerspace_id=space.pk)["processed"] == 1
    assert sweep_missing_loan_charges(makerspace_id=space.pk)["processed"] == 0
    case = payment.refund_cases.get()
    assert (case.reason_code, case.due_amount, case.status) == ("loan_not_collected", payment.amount, "open")
    assert not payment.refunds.exists()


def test_h03_reviewed_issue_replays_localized_box_scan_refusal_by_code(replay_env, monkeypatch):
    env = replay_env
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *_: object())
    monkeypatch.setattr("apps.hardware_requests.handover_boxes.gettext", lambda _: "Scannez le bac avant la remise.")
    command = envelope(env, "reviewed_issue", {"request_id": env.request.pk})
    assert prepare(env, command).status_code == 200

    for _ in range(2):
        rejected = execute(env, command)
        assert (rejected.status_code, rejected.data["code"]) == (400, "box_scan_required")
    row = ReplayCommand.objects.get(client_command_id=command["client_command_id"])
    assert (row.state, row.failure_code) == ("failed", "box_scan_required")
    env.request.refresh_from_db()
    assert env.request.status == HardwareRequest.Status.ACCEPTED


def test_t3b_p1_1_connect_rechecks_module_under_lock(settings, monkeypatch):
    from apps.makerspaces.guards import SurfaceOff
    from apps.makerspaces.module_install import install_module, uninstall_module
    from apps.payments import connect
    from apps.payments.models import PlatformStripeConnectSettings, StripeConnectOAuthState
    from tests.return_helpers import make_member, make_space

    space = make_space("fx-q-connect-admission")
    actor = make_member("fx-q-connect-manager", space)
    settings.STRIPE_CONNECT_REDIRECT_URI = "https://platform.example.test/connect/return"
    configured = SimpleNamespace(is_configured=True, stripe_connect_client_id="ca_test")
    load_settings = Mock(return_value=configured)
    monkeypatch.setattr(PlatformStripeConnectSettings, "load", load_settings)
    install_module(space, "payments", actor=actor)
    space.refresh_from_db()
    uninstall_module(type(space).objects.get(pk=space.pk), "payments", actor=actor)

    with pytest.raises(SurfaceOff) as refused:
        connect.create_onboarding(space, actor)
    assert (refused.value.status_code, refused.value.detail["code"]) == (404, "module_disabled")
    assert refused.value.detail["module"] == "payments"
    assert not StripeConnectOAuthState.objects.filter(makerspace=space).exists()
    load_settings.assert_not_called()

    install_module(space, "payments", actor=actor)
    assert connect.create_onboarding(space, actor).startswith("https://connect.stripe.com/oauth/authorize?")
    load_settings.assert_called_once_with()
    assert StripeConnectOAuthState.objects.get(makerspace=space).initiated_by == actor
    assert AuditLog.objects.filter(makerspace=space, action="payments.connect_onboarding_started").count() == 1
