"""Real reimbursement states and valid commands for all thirty HTTP operations."""
import json
from datetime import timedelta

from django.urls import resolve, reverse
from django.utils import timezone

from apps.event_reimbursements import award_workflow, claim_workflow, direct_booking
from apps.event_reimbursements.models import GrantAward
from tests.accounts.account_factories import grant_staff_role
from tests.accounts.test_reauthentication import PASSWORD
from tests.event_reimbursements.conftest import cmd
from tests.event_reimbursements.helpers import block, decision_data, participate, requested, submitted
from tests.modules.switch_matrix_object_helpers import client_for


def reimbursement_world(operation, native, make_world, monkeypatch):
    w = make_world()
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {
        "events.crew", "events.crew_claims", "events.staff_claims"})
    w.space.save(update_fields=["enabled_features"])
    # The events admission fence creates a tenant's first data key on its first PII write and audits it. Seed the
    # key here so the measured audit delta is the operation's own, not the one-off key creation. The product mints
    # the key when encryption is enabled OR a mandatory-encrypted field exists (services._require_enabled), and
    # reimbursement payee data is mandatory, so the setting alone (default False) is not the right guard.
    from django.conf import settings
    from apps.encryption.mandatory_fields import mandatory_fields
    if settings.PII_ENCRYPTION_ENABLED or mandatory_fields():
        from apps.encryption.tenant_preparation import prepare_tenant_key
        prepare_tenant_key(w.space.pk)
    # The owner remains the same person; the native staff grant is a real staff
    # track on that account, never a token relabelled to impersonate the owner.
    grant_staff_role(w.owner, w.space)
    name, method = operation.name, operation.method
    suffix = name.removeprefix("admin-event-reimbursement-")
    if suffix == "programme" and method == "POST":
        from apps.events.models import Event
        w.event = Event.objects.create(makerspace=w.space, title="Uninitialized reimbursement event",
            starts_at=w.event.starts_at, ends_at=w.event.ends_at, status="published",
            location="Workshop", location_kind="indoor")
    body, extra, objects = {}, {}, {"reimbursement": w.event, "programme": w.programme, "pool": w.pool}
    grant = award = claim = asset = line_id = None
    owner_command = name.startswith("member-")
    if name == "admin-event-reimbursement-programme":
        if method == "POST":
            body = cmd(currency="INR", initial_total_minor=1000000, initial_settings={})
        elif method == "PATCH":
            body = cmd(w.programme.version, policy_revision=w.programme.finance_policy_revision,
                settings={"award_accept_days": 9}, pool_id=w.pool.pk, expected_pool_version=w.pool.version,
                budget_delta_minor=1000, reason_code="budget_available")
    elif suffix == "crew-pool":
        body = cmd(initial_total_minor=50000)
    elif suffix == "staff-claim" or name == "member-event-reimbursement-request-submit" or (
            name == "member-event-reimbursement" and method == "POST"):
        registration = participate(w)
        if suffix == "staff-claim":
            body = cmd(beneficiary_registration_id=registration.pk, category="rail", amount_minor=10000,
                currency="INR", note="Travel support")
        elif name == "member-event-reimbursement-request-submit":
            body = cmd(reimbursement_request=block(w))
        else:
            body = cmd()
    elif suffix in {"request-decide", "direct-booking", "direct-booking-cancel", "request-list"} or name in {
            "member-event-reimbursement-request-withdraw", "member-event-reimbursement-award-accept",
            "member-event-reimbursement-award-decline"}:
        grant = requested(w)
        if suffix == "direct-booking-cancel":
            direct_booking.record(request=w.finance, event_id=w.event.pk, request_id=grant.pk,
                data=cmd(grant.version, expected_pool_version=w.pool.version, amount_minor=8000, currency="INR",
                    vendor="Travel provider", booked_on=timezone.now().date(), method="bank_transfer", reference="CX11B"))
            grant.refresh_from_db(); w.pool.refresh_from_db()
            body = cmd(grant.version, expected_pool_version=w.pool.version, reason="Incorrect travel date")
        elif suffix == "direct-booking":
            body = cmd(grant.version, expected_pool_version=w.pool.version, amount_minor=8000, currency="INR",
                vendor="Travel provider", booked_on=timezone.now().date(), method="bank_transfer", reference="CX11B")
        elif suffix == "request-decide":
            body = cmd(grant.version, expected_award_version=None, expected_pool_version=w.pool.version,
                outcome="award", amount_minor=10000, currency="INR", reason_code="need_based")
        elif "award-" in name:
            award_workflow.decide(request=w.finance, event_id=w.event.pk, request_id=grant.pk,
                data=cmd(grant.version, expected_award_version=None, expected_pool_version=w.pool.version,
                    outcome="award", amount_minor=10000, currency="INR", reason_code="need_based"))
            award = GrantAward.objects.get(request=grant)
            body = cmd(award.version, award_revision=award.revisions.get().revision)
        elif method != "GET":
            body = cmd(grant.version)
    else:
        # submitted() uses the real registration, QR attendance, draft and receipt
        # services. Restore an editable claim through its real return-for-info edge.
        claim, asset, line_id = submitted(w, monkeypatch)
        award, grant = claim.award, claim.award.request
        editable = name.startswith("member-event-receipt-") or suffix == "claim-extend" or (
            name == "member-event-reimbursement-claim" and method == "PUT") or name.endswith("claim-submit")
        if editable:
            value = decision_data(w, claim, line_id, 0, outcome="returned_for_info")
            value.update(line_decisions=[], info_due_at=timezone.now() + timedelta(days=5))
            claim_workflow.decide(request=w.finance, event_id=w.event.pk, claim_id=claim.pk, data=value)
            claim.refresh_from_db(); asset.refresh_from_db()
        if suffix in {"claim-correct-decision"} or name.endswith("claim-appeal"):
            claim_workflow.decide(request=w.finance, event_id=w.event.pk, claim_id=claim.pk,
                data=decision_data(w, claim, line_id, 6000, outcome="partially_approved"))
            claim.refresh_from_db()
        if suffix == "claim-review":
            body = decision_data(w, claim, line_id, 10000)
        elif suffix == "claim-correct-decision":
            body = decision_data(w, claim, line_id, 5000, outcome="partially_approved")
            body.pop("mode")
        elif suffix == "claim-extend":
            body = cmd(claim.version, due_revision=claim.due_revision, due_at=claim.info_due_at + timedelta(days=2),
                reason_code="deadline_extension", note="Travel evidence delayed")
        elif suffix == "attendance-attest":
            registration = grant.registration
            body = cmd(claim.version, registration_id=registration.pk,
                expected_attendance_revision=registration.attendance_revision,
                attended_at=w.event.starts_at + timedelta(hours=1), venue_evidence_refs=["staff:venue-desk"],
                reason_code="attendance_exception", note="Venue desk confirms attendance")
        elif suffix == "receipt-override":
            from apps.payments.event_payouts.receipt_models import ReceiptUse
            use = ReceiptUse.objects.get(makerspace=w.space, sha256=asset.sha256)
            body = cmd(claim.version, asset_id=asset.pk, expected_receipt_use_version=use.version,
                receipt_total_minor=10000, original_currency="INR", allocations=[{
                    "claim_uuid": claim.uuid, "line_uuid": line_id, "original_amount_minor": 10000}],
                reason_code="receipt_shared", note="Finance confirms the exact allocation")
        elif name.endswith("claim-appeal"):
            body = cmd(claim.version, current_revision=claim.current_revision_id, statement="Additional evidence")
        elif name.endswith("claim-submit"):
            body = cmd(claim.version, current_revision=claim.current_revision_id)
        elif name == "member-event-reimbursement-claim" and method == "PUT":
            body = cmd(claim.version, lines=json.loads(claim.draft_payload)["lines"])
        elif name == "member-event-receipt-file-create":
            from types import SimpleNamespace
            from apps.payments.event_payouts import attachment_storage
            # Replace only the external SDK; allocation, quotas, policy, audit and
            # transaction boundaries remain real. No object bytes are needed here.
            monkeypatch.setattr(attachment_storage, "client", lambda **kwargs: SimpleNamespace(
                generate_presigned_post=lambda **values: {"url": "https://storage.example.test/stage", "fields": {}}))
            body = cmd(claim_uuid=claim.uuid, question_id="receipt", filename="receipt.pdf", bytes=10, mime="application/pdf")
        elif name == "member-event-receipt-file-detail" and method == "DELETE":
            # A new, unused ready receipt can be discarded; the submitted receipt
            # remains attached and immutable in its historical revision.
            from tests.event_reimbursements.helpers import receipt
            asset = receipt(w, claim, 10000, digest="b" * 64)
            body = cmd(asset.version)
        elif name == "member-event-receipt-file-complete":
            from apps.payments.event_payouts import attachment_uploads
            from django.db import transaction
            with transaction.atomic():
                asset = attachment_uploads.create_locked(makerspace=w.space, event_id=w.event.pk,
                    event_title=w.event.title, owner=w.owner, actor=w.owner, binding_kind="claim",
                    binding_uuid=claim.uuid, data={"question_id": "receipt", "filename": "new.pdf",
                                                  "bytes": 10, "mime": "application/pdf"})
            body = cmd(asset.version, generation=asset.generation)
        if name in {"member-event-receipt-file-detail", "member-event-receipt-file-complete"} and method != "GET":
            from django.conf import settings
            from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
            FinanceObjectCleanup.objects.get_or_create(source_makerspace_id=w.space.pk, asset_id=asset.pk,
                bucket=settings.AWS_STORAGE_BUCKET_NAME, staging_key=asset.staging_key, object_key=asset.object_key)
    for key, row in (("grant", grant), ("award", award), ("claim", claim), ("asset", asset)):
        if row is not None:
            row.refresh_from_db()
            objects[key] = row
    if suffix in {"request-decide", "direct-booking", "direct-booking-cancel"}:
        extra["request_id"] = grant.pk
    if suffix in {"claim-detail", "claim-review", "claim-extend", "attendance-attest", "receipt-override", "claim-correct-decision"}:
        extra["claim_id"] = claim.pk
    if name in {"member-event-receipt-file-detail", "member-event-receipt-file-complete"}:
        extra["asset_id"] = asset.pk
    kwargs = {"pk": w.event.pk, **extra}
    if owner_command:
        kwargs["makerspace_id"] = w.space.pk
    actor = w.owner if owner_command else w.manager
    client = client_for(actor, w.space, native)
    if native:
        from tests.modules.test_switch_matrix_objects_rest_additional_support import reauthenticate
        reauthenticate(client, actor, password=PASSWORD)
    # JSONRenderer doesn't serialize UUID/date objects in a request; use DRF's encoder.
    from rest_framework.utils.encoders import JSONEncoder
    body = json.loads(json.dumps(body, cls=JSONEncoder))
    return w.space, client, objects, reverse(name, kwargs=kwargs), body


def probe_foreign(operation, client, url, body, native, *, disabled=None):
    """506 staff admission; public audience context differs from addressed claims (520)."""
    from tests.modules.switch_matrix_object_helpers import response_pair
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
    from tests.modules.test_switch_matrix_objects_rest_additional_support import send
    expected = operation.foreign_native if native else operation.foreign_browser
    public_context = (not native and operation.target == "reimbursement" and operation.name in {
        "member-event-reimbursement", "member-event-reimbursement-request-submit"})
    if public_context:
        # Public account-audience events permit discovery of one's OWN empty context.
        # A canonical registration is still mandatory to create/submit a request.
        expected = ((404, "module_disabled") if disabled else (200, None)
                    if operation.method == "GET" else (409, "canonical_participation_required"))
    with no_domain_writes():
        response = send(client, operation, url, body)
    assert response_pair(response) == expected, (operation, disabled, getattr(response, "data", None))
    if public_context and expected == (200, None):
        assert set(response.data) == {"available", "programme", "request_context", "request", "award", "claim", "allowed_actions",
                                      "timezone_name"}
        assert (response.data["available"], response.data["request"], response.data["award"], response.data["claim"]) == (True, None, None, None)
        assert response.data["allowed_actions"] == ["create_request", "submit_request"]
    if public_context and disabled:
        assert response.data["module"] == disabled
    if operation.target == "reimbursement" and operation.name.startswith("admin-") and not native:
        kwargs = {**resolve(url).kwargs, "pk": 2147483647}
        with no_domain_writes():
            absent = send(client, operation, reverse(operation.name, kwargs=kwargs), body)
        assert response_pair(absent) == (403, "permission_denied")
        assert absent.content == response.content

