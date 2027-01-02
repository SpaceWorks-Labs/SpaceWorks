"""Stage 4 backend regressions for concealed lookups, settlement and immutable evidence."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace
import tarfile
from unittest.mock import Mock

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup.digests import DEPLOYMENT_FORMAT_WITH_RESTORE_FACTS
from apps.backup.management.commands.backup_control import Command
from apps.backup.models import BackupArchive, RestoreOperation
from apps.backup.object_restore import authenticated_restore_objects
from apps.boxes.models import QrScanEvent
from apps.events import services
from apps.events.models import EventTicketType
from apps.hardware_requests.models import PublicToolLoan, ReturnEvent
from apps.inventory.models import InventoryAsset, TrackingMode
from apps.payments import services_refunds, stripe_client
from apps.payments.capture_flags import receipt_held
from apps.payments.models import Payment, PaymentCaptureFlag, PaymentDocument, Refund, RefundCase
from apps.payments.refund_dispatch_recovery import resume_refund_dispatches
from apps.payments.refund_policy import capture_payment_key
from apps.payments_rail.provider_poll import find_refund
from apps.space_controls.models import SpaceControlState
from tests.backup.import_preflight_test_support import SOURCE_HASH, make_import_fixture
from tests.backup.test_archive_manifest_v3 import _permit_remaining_preflight
from tests.completeness.test_bulk_lookup_contract import _row, _snapshot, _space
from tests.events.test_lane_b_restore import cancel, setup_restore
from tests.fixed_roles.helpers import staff_account
from tests.l5_local.helpers import switch
from tests.l5_local.test_capture_flags import _online, _paid
from tests.payments.test_refunds import FakeStripe, paid_deposit, stripe_space
from tests.return_helpers import authenticated_client
from tests.test_admin_direct_loans import (
    allow_uploaded, authed, direct_payload, direct_url, make_admin, make_asset_qr, make_product,
    make_return_evidence, make_space, return_body,
)

pytestmark = pytest.mark.django_db


def test_locked_bulk_request_never_skips_a_foreign_id_before_the_locked_id():
    own_space, foreign_space = _space("rev-bulk-own"), _space("rev-bulk-foreign")
    actor = staff_account(own_space, "rev-inventory-manager", "inventory_manager")
    borrower = User.objects.create_user("rev-borrower", email="rev-borrower@example.test", access_status="active")
    own = _row("requests", own_space, borrower, actor)
    foreign = _row("requests", foreign_space, borrower, actor)
    SpaceControlState.objects.update_or_create(makerspace=own_space, defaults={
        "read_only_at": timezone.now(), "read_only_source": "manual", "read_only_reason": "Maintenance",
    })
    client = authenticated_client(actor)
    url = reverse("admin-bulk-requests", args=["accept"])
    before = _snapshot(own)

    for first_id in (foreign.pk, foreign.pk + 1000000):
        response = client.post(url, {"ids": [first_id, own.pk]}, format="json")
        assert (response.status_code, response.json()["code"],
                response.json()["failed_id"], response.json()["cause"]) == (409, "bulk_failed", first_id, "not_found")
        assert _snapshot(own) == before


def test_bulk_rejection_preflights_missing_and_foreign_ids_before_invalid_transition(monkeypatch):
    from apps.hardware_requests import workflow

    own_space, foreign_space = _space("rev3-bulk-own"), _space("rev3-bulk-foreign")
    actor = staff_account(own_space, "rev3-inventory-manager", "inventory_manager")
    borrower = User.objects.create_user("rev3-borrower", email="rev3-borrower@example.test", access_status="active")
    own = _row("requests", own_space, borrower, actor)
    type(own).objects.filter(pk=own.pk).update(status="accepted")
    own.refresh_from_db()
    foreign = _row("requests", foreign_space, borrower, actor)
    SpaceControlState.objects.update_or_create(makerspace=foreign_space, defaults={
        "read_only_at": timezone.now(), "read_only_source": "manual", "read_only_reason": "Maintenance",
    })
    client = authenticated_client(actor)
    single = client.post(reverse("admin-bulk-requests", args=["reject"]),
                         {"ids": [own.pk], "reason": "Reviewed"}, format="json")
    assert (single.status_code, single.json()["code"], single.json()["failed_id"]) == (409, "bulk_failed", own.pk)
    assert single.json()["cause"] == "Cannot reject hardware request with status accepted."

    reject = Mock(side_effect=AssertionError("Workflow ran before bulk visibility was resolved"))
    monkeypatch.setattr(workflow, "reject_request", reject)
    url = reverse("admin-bulk-requests", args=["reject"])
    before = _snapshot(own), _snapshot(foreign)
    replies = []
    for invalid in (foreign.pk + 1000000, foreign.pk):
        response = client.post(url, {"ids": [own.pk, invalid], "reason": "Reviewed"}, format="json")
        assert (response.status_code, response.json()["code"], response.json()["failed_id"],
                response.json()["cause"]) == (409, "bulk_failed", invalid, "not_found")
        replies.append({**response.json(), "failed_id": None})
    assert replies[0] == replies[1]
    assert (_snapshot(own), _snapshot(foreign)) == before
    reject.assert_not_called()


@pytest.mark.parametrize("legacy", [True, False], ids=["signed-v3", "signed-v4"])
def test_restore_facts_are_required_only_for_the_new_archive_format(tmp_path, monkeypatch, settings, legacy):
    fixture = make_import_fixture(tmp_path)
    if not legacy:
        fixture.manifest["format"] = DEPLOYMENT_FORMAT_WITH_RESTORE_FACTS
        fixture.write()
    archive_id = fixture.manifest["archive_id"]
    archive = BackupArchive.objects.create(
        id=archive_id, scope="deployment", status="available", age_encrypted=True,
        object_key=f"backup-archives/deployment/{archive_id}.tar.age", archive_sha256=fixture.expected_sha256,
        expires_at=timezone.now() + timedelta(days=1), manifest=fixture.manifest,
    )
    restore = RestoreOperation.objects.create(archive=archive, kind="rollback_in_place", stage="claimed")
    _permit_remaining_preflight(monkeypatch, settings, tmp_path)
    monkeypatch.setattr(Command, "_build_info", staticmethod(lambda: {"source_hash": SOURCE_HASH}))
    extracted = tmp_path / "extracted"
    with tarfile.open(fixture.bundle) as bundle:
        bundle.extractall(extracted, filter="data")
    args = (
        "backup_control", "preflight", str(restore.pk), "--bundle", str(extracted),
        "--encrypted-file", str(fixture.encrypted), "--decrypted-bundle", str(fixture.bundle),
    )
    if legacy:
        for name, value in fixture.secrets.items():
            monkeypatch.setenv(name, value)
        settings.EVENT_STATION_PIN_PEPPER = fixture.secrets["EVENT_STATION_PIN_PEPPER"]
        monkeypatch.setenv("SECRET_KEY", "wrong-host-key")
        with pytest.raises(CommandError, match=r"\[continuity_secret_mismatch\]"):
            call_command(*args)
        restore.refresh_from_db()
        assert restore.stage == "claimed"
        monkeypatch.setenv("SECRET_KEY", fixture.secrets["SECRET_KEY"])
        output = StringIO()
        call_command(*args, stdout=output)
        assert output.getvalue().strip() == "preflight-ok"
        assert authenticated_restore_objects(restore, extracted, extracted / "manifest.json") == {
            "storage": {"objects": []},
        }
    else:
        with pytest.raises(CommandError, match=r"\[missing_component\]"):
            call_command(*args)
    restore.refresh_from_db()
    assert restore.stage == ("preflight" if legacy else "claimed")


def test_mismatched_late_capture_holds_the_receipt_even_with_capture_flags_disabled():
    space, _, payment = _online("rev-late-mismatch")
    switch(space, "billing.capture_flags", on=False)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.CANCELED)

    _paid(space, "rev-late-mismatch", "evt_rev_late", 9000)

    payment.refresh_from_db()
    flag = PaymentCaptureFlag.objects.get(payment=payment, kind="late")
    case = RefundCase.objects.get(payment=payment, separate_capture=True)
    assert (payment.status, flag.captured_amount, flag.refund_case_id) == ("paid_online", Decimal("90"), case.pk)
    assert (case.status, case.due_amount, case.policy_snapshot["receipt_hold"]) == ("open", Decimal("90"), True)
    assert receipt_held(payment)
    assert not PaymentDocument.objects.filter(payment=payment, kind="receipt").exists()
    assert not Refund.objects.filter(payment=payment).exists()


@pytest.mark.parametrize("scheduled", [False, True], ids=["same-client-key", "scheduled-recovery"])
@pytest.mark.django_db(transaction=True)
def test_a_committed_refund_is_dispatched_after_the_original_process_stops(monkeypatch, scheduled):
    space, actor = stripe_space("rev-refund-restart", monkeypatch, [{"id": "re_rev", "status": "succeeded"}])
    payment = paid_deposit(space, actor)
    command = dict(amount=Decimal("5"), reason="Approved return", actor=actor, idempotency_key="rev-restart")
    # Commit the same first step the staff API uses, then leave it before dispatch.
    refund = services_refunds._open_refund(payment, **command)
    assert refund.status == "pending" and not FakeStripe.calls

    if scheduled:
        monkeypatch.setattr("apps.payments_rail.provider_poll.find_refund", lambda *_: None)
        controls, _ = SpaceControlState.objects.update_or_create(makerspace=space, defaults={
            "read_only_at": timezone.now(), "read_only_source": "manual",
        })
        resume_refund_dispatches(makerspace_id=space.pk)
        assert not FakeStripe.calls
        controls.read_only_at = None
        controls.read_only_source = ""
        controls.save(update_fields=["read_only_at", "read_only_source"])
        resume_refund_dispatches(makerspace_id=space.pk)
    else:
        assert services_refunds.refund_payment(payment, **command).pk == refund.pk

    assert list(payment.refunds.values_list("pk", "status", "external_refund_id")) == [
        (refund.pk, "succeeded", "re_rev"),
    ]
    assert len(FakeStripe.calls) == 1
    params, options = FakeStripe.calls[0]
    assert (params["payment_intent"], params["amount"], options["idempotency_key"]) == (
        "pi_1", 500, f"payment-refund-{refund.pk}",
    )


def test_retry_reuses_the_provider_key_after_a_lost_refund_response(monkeypatch):
    space, actor = stripe_space("rev-refund-timeout", monkeypatch, [
        TimeoutError("The response was lost"), {"id": "re_recovered", "status": "succeeded"},
    ])
    payment = paid_deposit(space, actor)
    refund = services_refunds.refund_payment(payment, amount=Decimal("5"), reason="Approved",
                                            actor=actor, idempotency_key="rev-timeout")
    assert (refund.status, refund.external_refund_id) == ("pending", None)
    monkeypatch.setattr("apps.payments_rail.provider_poll.find_refund", lambda *_: None)
    resume_refund_dispatches(refund.created_at + timedelta(minutes=6), makerspace_id=space.pk)
    refund.refresh_from_db()
    assert (refund.status, refund.external_refund_id) == ("succeeded", "re_recovered")
    assert len(FakeStripe.calls) == 2 and FakeStripe.calls[0] == FakeStripe.calls[1]
    assert payment.refunds.count() == 1


def test_refund_lookup_uses_the_capture_that_staff_approved(monkeypatch):
    space, actor = stripe_space("rev-duplicate-refund", monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_original")
    flag = PaymentCaptureFlag.objects.create(
        makerspace=space, payment=payment, kind="duplicate", provider="stripe", provider_payment_id="pi_duplicate",
        captured_amount=Decimal("10"), resolution="refund_case", resolved_at=timezone.now(), resolved_by=actor,
    )
    refund = Refund.objects.create(
        payment=payment, provider="stripe", currency="usd", amount=Decimal("5"), created_by=actor,
        capture_payment_key=capture_payment_key(flag.provider_payment_id),
    )
    sdk = Mock()

    def list_refunds(*, params, options):
        assert options == {"stripe_account": "acct_rev"}
        rows = [{"id": "re_duplicate", "status": "succeeded", "metadata": {"refund_id": str(refund.pk)}}]
        return {"data": rows if params["payment_intent"] == "pi_duplicate" else []}

    sdk.v1.refunds.list.side_effect = list_refunds
    monkeypatch.setattr(stripe_client, "build_client", lambda source: sdk)
    found = find_refund(refund, SimpleNamespace(provider="connect", connected_account_id="acct_rev"))
    assert found == ("re_duplicate", "succeeded")
    sdk.v1.refunds.create.assert_not_called()


def test_scan_for_an_issued_tool_cannot_be_recorded_as_the_return_of_another_tool(monkeypatch, settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    space = make_space("rev-partial-assets")
    staff = make_admin(space)
    product = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=2, available_quantity=2)
    scanned, resolved = [InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=tag)
                         for tag in ("REV-A", "REV-B")]
    scan_qr, other_qr = [make_asset_qr(space, asset) for asset in (scanned, resolved)]
    client = authed(staff)
    issued = client.post(direct_url(space), direct_payload(qr_payloads=[scan_qr.payload, other_qr.payload]), format="json")
    assert issued.status_code == 201
    loan = PublicToolLoan.objects.get(makerspace=space)
    evidence = make_return_evidence(space, staff)
    allow_uploaded(monkeypatch)
    body = return_body(evidence, qr_payload=scan_qr.payload, resolutions=[{
        "item_id": loan.request.items.get().pk, "returned": 1,
        "assets": [{"asset_id": resolved.pk, "outcome": "returned"}],
    }])
    response = client.post(f"/api/v1/admin/direct-loans/{loan.pk}/return", {**body, "allow_partial": True}, format="json")

    assert (response.status_code, response.json()["code"]) == (400, "return_validation_error")
    assert list(InventoryAsset.objects.filter(product=product).order_by("pk").values_list("status", flat=True)) == [
        "issued", "issued",
    ]
    product.refresh_from_db()
    assert (product.available_quantity, product.issued_quantity) == (0, 2)
    assert not QrScanEvent.objects.filter(request=loan.request, context=QrScanEvent.Context.RETURN).exists()
    assert not ReturnEvent.objects.filter(request=loan.request).exists()


def test_restore_reports_a_conflict_after_the_member_reregisters_on_a_paid_ticket():
    space, staff, event, owner, original = setup_restore()
    cancelled = cancel(original, staff)
    paid = EventTicketType.objects.create(makerspace=space, event=event, name="Paid", amount=Decimal("10"))
    replacement = services.register(event, member=owner, actor=staff, staff_registration=True, ticket_type_id=paid.pk)
    assert replacement.pk != original.pk
    before = (replacement.status, replacement.version)

    response = authenticated_client(staff).post(reverse("admin-event-registration-restore", args=[cancelled.pk]),
                                                {}, format="json")

    assert (response.status_code, response.json()["code"]) == (409, "duplicate_registration")
    cancelled.refresh_from_db()
    replacement.refresh_from_db()
    assert cancelled.status == "cancelled" and cancelled.cancelled_at is not None
    assert (replacement.status, replacement.version) == before
    assert not AuditLog.objects.filter(action="event.registration_restored").exists()
