import pytest
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.accounts import pii_access
from apps.accounts.pii_presentation import MASK
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.makerspaces import guest_pass_issue
from apps.space_controls.models import SpaceControlState
from tests.hardware_requests.test_direct_loan_member_search_uxfix2 import _world
from tests.makerspaces.test_membership_j1 import user
from tests.stage4.helpers import bearer_client
from tests.test_hardware_admin_actions import (
    admin_client, changelist_url, make_hardware_request, make_superadmin, review_url,
)

pytestmark = pytest.mark.django_db(transaction=True)


def test_control_review_masks_contact_until_the_space_window_opens():
    root = make_superadmin()
    loan_request = make_hardware_request()
    contact = {
        "requester_name": "Private Borrower Name",
        "requester_contact_email": "private-borrower@example.test",
        "requester_contact_phone": "+12025550124",
    }
    for field, value in contact.items():
        setattr(loan_request, field, value)
    loan_request.save(update_fields=contact.keys())
    browser = admin_client(root)

    hidden = browser.get(review_url(loan_request))
    assert hidden.status_code == 200
    assert [hidden.context["hardware_request"][field] for field in contact] == [MASK] * 3
    for value in contact.values():
        assert value.encode() not in hidden.content

    pii_access.open_grant(root, loan_request.makerspace, "Review the borrower's confirmed details")
    visible = browser.get(review_url(loan_request))
    assert visible.status_code == 200
    for value in contact.values():
        assert value.encode() in visible.content


def test_control_review_rejects_blank_posted_quantity():
    loan_request = make_hardware_request()
    item = loan_request.items.get()
    browser = admin_client(make_superadmin())
    response = browser.post(review_url(loan_request), {
        "accept": "1", f"accepted_quantity_{item.pk}": "",
    })
    assert response.status_code == 302
    assert response.url == review_url(loan_request)
    assert [str(message) for message in get_messages(response.wsgi_request)] == [
        f"Accepted quantity for item {item.pk} must be a whole number.",
    ]
    loan_request.refresh_from_db()
    assert loan_request.status == HardwareRequest.Status.PENDING_APPROVAL


def test_control_review_records_actor_when_admitting_a_read_only_write():
    root = make_superadmin()
    loan_request = make_hardware_request()
    SpaceControlState.objects.create(
        makerspace=loan_request.makerspace, read_only_at=timezone.now(),
        read_only_source=SpaceControlState.ReadOnlySource.MANUAL,
    )

    response = admin_client(root).post(review_url(loan_request), {"accept": "1"})

    assert response.status_code == 302 and response.url == changelist_url()
    loan_request.refresh_from_db()
    assert loan_request.status == HardwareRequest.Status.ACCEPTED
    bypass = AuditLog.objects.get(makerspace=loan_request.makerspace, action="space_control.superadmin_bypass")
    assert (bypass.actor_id, bypass.meta) == (root.pk, {"bypass_space_control": "read_only", "path": "control"})


def test_direct_loan_list_bounds_ids_before_conversion_and_accepts_bigint_ids():
    from tests.account_split.p1_helpers import staff

    loan_request = make_hardware_request()
    space = loan_request.makerspace
    space.enabled_features = sorted(set(space.enabled_features) | {"inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    manager, _ = staff(space, "line-loans-id-manager", role="space_manager")
    loan = PublicToolLoan.objects.create(
        pk=2_147_483_648, makerspace=space, request=loan_request,
        requester=loan_request.requester, source=PublicToolLoan.Source.ADMIN_DIRECT,
        target_type="direct", target_id=loan_request.pk,
    )
    client = bearer_client(manager)
    url = reverse("hardware_requests:direct-loans", args=[space.pk])
    present = client.get(url, {"id": loan.pk})
    assert present.status_code == 200
    assert [row["id"] for row in present.data["results"]] == [loan.pk]
    for value in ("9" * 5000, str(2**63)):
        absent = client.get(url, {"id": value})
        assert absent.status_code == 200
        assert absent.data["results"] == []


def test_direct_loan_page_fetches_issued_assets_once():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.hardware_requests.models import HardwareRequestItem
    from apps.inventory.models import InventoryAsset, TrackingMode
    from tests.return_helpers import make_product

    space, manager = _world("line-loans-asset-queries")
    product = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL)
    expected = {}
    for index in range(2):
        row = HardwareRequest.objects.create(
            makerspace=space, requester=manager, status=HardwareRequest.Status.ISSUED,
        )
        item = HardwareRequestItem.objects.create(
            request=row, product=product, requested_quantity=1, accepted_quantity=1, issued_quantity=1,
        )
        asset = InventoryAsset.objects.create(
            makerspace=space, product=product, asset_tag=f"line-loans-{index}", status=InventoryAsset.Status.ISSUED,
        )
        loan = PublicToolLoan.objects.create(
            makerspace=space, request=row, requester=manager, source=PublicToolLoan.Source.ADMIN_DIRECT,
            target_type="direct", target_id=row.pk, asset_ids=[str(asset.pk) if index else asset.pk],
        )
        expected[loan.pk] = (item.pk, [{"asset_id": asset.pk, "asset_tag": asset.asset_tag}])

    client = bearer_client(manager)
    with CaptureQueriesContext(connection) as queries:
        response = client.get(reverse("hardware_requests:direct-loans", args=[space.pk]))
    assert response.status_code == 200
    assert {row["id"]: (row["return_items"][0]["item_id"], row["return_items"][0]["assets"])
            for row in response.data["results"]} == expected
    assert sum('FROM "inventory_inventoryasset"' in query["sql"] for query in queries) == 1


def test_unit_limited_issue_cannot_fall_back_to_a_guest_pass(monkeypatch):
    from apps.makerspaces import member_unit_scope

    space, manager = _world("line-loans-scope")
    guest = user("line-loans-scope-guest")
    guest_pass_issue.issue_staff_pass(manager, space, guest)
    monkeypatch.setattr(member_unit_scope, "unit_paths_for", lambda *args: ["/unassigned/"])
    client = bearer_client(manager)
    response = client.post(reverse("hardware_requests:direct-loans", args=[space.pk]), {
        "borrower_id": guest.pk, "evidence_id": 1, "items": [{"product_id": 1, "quantity": 1}],
    }, format="json")
    assert (response.status_code, response.data["code"]) == (403, "permission_denied")



def test_pass_end_sweep_applies_the_limit_to_loans_within_one_pass():
    from datetime import timedelta

    from apps.hardware_requests.guest_liability import record_outstanding_at_pass_end
    from apps.maintenance.incidents.models import Incident
    from apps.makerspaces.models import GuestPass
    from tests.hardware_requests.test_guest_lending_223 import _incidents_on, _loan
    from tests.makerspaces.test_guest_passes import _space, _sponsor

    space = _space("line-loans-pass")
    _incidents_on(space)
    guest = user("line-loans-pass-guest")
    guest_pass, _ = guest_pass_issue.issue_sponsored_pass(_sponsor(space), space, guest)
    now = timezone.now()
    GuestPass.objects.filter(pk=guest_pass.pk).update(
        valid_from=now - timedelta(hours=3), valid_until=now - timedelta(minutes=1),
    )
    loans = [
        _loan(space, guest, status=HardwareRequest.Status.ISSUED, issued_at=now - timedelta(hours=2))
        for _ in range(2)
    ]
    incidents = Incident.objects.filter(guest_pass=guest_pass)
    assert record_outstanding_at_pass_end(now, makerspace=space, limit=1) == 1
    assert list(incidents.values_list("loan_id", flat=True)) == [loans[0].pk]
    assert record_outstanding_at_pass_end(now, makerspace=space, limit=1) == 1
    assert set(incidents.values_list("loan_id", flat=True)) == {loan.pk for loan in loans}
    assert record_outstanding_at_pass_end(now, makerspace=space, limit=1) == 0


@pytest.mark.parametrize("kind", ["reviewed_return", "direct_return"])
def test_kiosk_return_forwards_the_validated_scan_source(monkeypatch, kind):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.hardware_requests import kiosk_online_commands as online
    from apps.hardware_requests.kiosk_serializers import KioskOnlineCommandSerializer

    target = SimpleNamespace(pk=1, request_id=2)
    service = Mock(return_value=target)
    payload = {"evidence_id": 3, "capture_source": "camera",
               "resolutions": [{"item_id": 4, "returned": 1}]}
    if kind == "reviewed_return":
        payload.update(request_id=target.pk, remark="Returned", box_code="box")
        monkeypatch.setattr(online, "_request", lambda *args: target)
        monkeypatch.setattr(online.workflow, "return_items", service)
        monkeypatch.setattr(online, "AdminRequestSerializer", lambda _, **kwargs: SimpleNamespace(data={}))
    else:
        payload.update(loan_id=target.pk, notes="Returned", allow_partial=True)
        monkeypatch.setattr(online, "_direct_loan", lambda *args: target)
        monkeypatch.setattr(online.direct_loan_workflow, "return_direct_loan", service)
        monkeypatch.setattr(online, "DirectLoanSerializer", lambda _, **kwargs: SimpleNamespace(data={}))
    serializer = KioskOnlineCommandSerializer(data={"kind": kind, "version": 1, "payload": payload})
    assert serializer.is_valid(), serializer.errors
    online.dispatch_validated(
        station=SimpleNamespace(makerspace=object()), user=object(), kind=kind,
        payload=serializer.validated_data["payload"],
    )
    assert service.call_count == 1
    assert service.call_args.kwargs["capture_source"] == "camera"
    if kind == "direct_return":
        assert service.call_args.kwargs["allow_partial"] is True


def test_staff_waitlist_invalid_product_filters_are_empty():
    space, manager = _world("line-loans-wait")
    space.enabled_features = [*space.enabled_features, "loans.enabled", "loans.waitlist"]
    space.save(update_fields=["enabled_features"])
    client = bearer_client(manager)
    url = reverse("hardware_requests:staff-loan-waitlist", args=[space.pk])
    for value in ("\u00b2", "9" * 5000, str(2**63)):
        response = client.get(url, {"product": value})
        assert response.status_code == 200
        assert response.data == []


def test_direct_issue_enforces_product_borrowing_rules_and_preserves_stock(monkeypatch):
    from tests.groupings.test_eligibility_hooks import rule
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

    space, client, actor, product, evidence, _ = handout_world(False, monkeypatch)
    rule(space, "loan", "invite", f"product:{product.pk}")
    stock = product.available_quantity
    response = client.post(reverse("hardware_requests:direct-loans", args=[space.pk]), {
        "borrower_id": actor.pk, "evidence_id": evidence.pk,
        "items": [{"product_id": product.pk, "quantity": 1}],
    }, format="json")
    assert (response.status_code, response.data["code"]) == (403, "invite_required")
    product.refresh_from_db()
    assert product.available_quantity == stock
    assert not PublicToolLoan.objects.filter(makerspace=space).exists()



def test_direct_return_conceals_a_loan_outside_the_operators_unit(monkeypatch):
    from apps.hardware_requests.direct_loan_workflow import issue_direct_loan
    from apps.makerspaces import member_unit_scope
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    loan = issue_direct_loan(
        space, actor, borrower=actor, evidence_id=issue.pk, remark="Issue",
        qr_payloads=[], items=[{"product_id": product.pk, "quantity": 1}],
    )
    monkeypatch.setattr(member_unit_scope, "unit_paths_for", lambda *args: ["/unassigned/"])
    response = client.post(reverse("hardware_requests:direct-loan-return", args=[loan.pk]), {
        "evidence_id": returned.pk, "notes": "Return",
        "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 1}],
    }, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT


def test_direct_loan_legacy_qr_is_still_required_and_matches_its_scan():
    from types import SimpleNamespace

    from django.db import transaction

    from apps.hardware_requests.direct_loan_returns import _return_scan_qr
    from apps.hardware_requests.direct_loan_serializers import DirectLoanSerializer
    from apps.hardware_requests.workflow_errors import RequestValidationError
    from tests.return_helpers import make_box

    request = make_hardware_request()
    from apps.boxes.models import QrCode
    box = make_box(request.makerspace)
    qr = QrCode.objects.create(
        makerspace=request.makerspace, payload=box.code, target_type=QrCode.TargetType.BOX, target_id=box.pk,
    )
    loan = SimpleNamespace(qr_code_id=qr.pk, qr_ids=[], container_id=None, makerspace=request.makerspace)
    assert DirectLoanSerializer().get_return_scan_required(loan) is True
    with pytest.raises(RequestValidationError) as refused:
        _return_scan_qr(loan, "")
    assert refused.value.replay_code == "qr_mismatch"
    with transaction.atomic():
        assert _return_scan_qr(loan, qr.payload).pk == qr.pk


@pytest.mark.parametrize("event", ["cancelled", "expired"])
def test_terminal_hardware_notice_checks_its_own_mute_key(event, monkeypatch):
    from types import SimpleNamespace

    from apps.hardware_requests import notifications_p2_email as policy

    row = make_hardware_request(status=event)
    row.requester_contact_email = "terminal-notice@example.test"
    row.save(update_fields=["requester_contact_email"])
    envelope = SimpleNamespace(
        makerspace=row.makerspace, makerspace_id=row.makerspace_id, source_id=row.pk,
        source_kind="hardware.request", audience="requester", event=event, stream="hardware",
        recipient_id=row.requester_id,
    )
    checked = []
    monkeypatch.setattr(policy, "is_requester_muted", lambda _, stream, key: checked.append((stream, key)) or False)
    assert policy.allowed(envelope) is True
    assert checked == [("hardware", event)]
    monkeypatch.setattr(policy, "is_requester_muted", lambda _, stream, key: key == event)
    assert policy.allowed(envelope) is False


def test_waitlist_offer_delivery_and_claim_expire_even_before_cleanup():
    from datetime import timedelta
    from types import SimpleNamespace

    from django.db import transaction
    from rest_framework.exceptions import ValidationError

    from apps.hardware_requests import notifications_loans, waitlist
    from apps.hardware_requests.models_loans import LoanWaitlistEntry

    request = make_hardware_request()
    space = request.makerspace
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"request_workflow"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled", "loans.waitlist"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    item = request.items.select_related("product").get()
    now = timezone.now()
    entry = LoanWaitlistEntry.objects.create(
        makerspace=space, product=item.product, user=request.requester, quantity=1, held_quantity=1,
        status=LoanWaitlistEntry.Status.OFFERED, offered_at=now - timedelta(hours=1), offer_expires_at=now,
    )
    envelope = SimpleNamespace(
        makerspace_id=space.pk, source_id=entry.pk, recipient_id=request.requester_id,
        audience="requester", revision=notifications_loans._entry_revision(entry),
    )
    assert notifications_loans.eligible_waitlist(envelope) is False
    with transaction.atomic(), pytest.raises(ValidationError) as refused:
        waitlist.claim(entry.pk, space, request.requester, [{"product": item.product, "quantity": 1}])
    assert refused.value.status_code == 400 and refused.value.get_codes() == {"waitlist_entry_id": "invalid"}
    entry.refresh_from_db()
    assert (entry.status, entry.held_quantity) == (LoanWaitlistEntry.Status.OFFERED, 1)


def test_equal_created_times_keep_waitlist_positions_in_primary_key_order():
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    from apps.hardware_requests.waitlist import position

    request = make_hardware_request()
    first = LoanWaitlistEntry.objects.create(
        makerspace=request.makerspace, product=request.items.get().product, user=request.requester, quantity=1,
    )
    second = LoanWaitlistEntry.objects.create(
        makerspace=first.makerspace, product=first.product, user=user("line-loans-wait-tie"), quantity=1,
    )
    LoanWaitlistEntry.objects.filter(pk=second.pk).update(created_at=first.created_at)
    second.refresh_from_db()
    assert (position(first), position(second)) == (1, 2)


def test_controlled_triage_keeps_the_physical_return_time():
    from datetime import timedelta

    from django.db import transaction

    from apps.hardware_requests.workflow import close_returned_with_issue
    from apps.hardware_requests.workflow_utils import locked_request

    row = make_hardware_request(HardwareRequest.Status.RETURNED)
    original = timezone.now() - timedelta(days=3)
    row.closed_at = original
    row.save(update_fields=["closed_at"])
    actor = make_superadmin()
    with transaction.atomic():
        close_returned_with_issue(locked_request(row), actor, problem_report_id=1)
    row.refresh_from_db()
    assert (row.status, row.closed_at) == (HardwareRequest.Status.CLOSED_WITH_ISSUE, original)


def test_chain_queries_match_the_product_before_the_loan_limit(django_assert_num_queries):
    from apps.hardware_requests.models import HardwareRequestItem
    from apps.hardware_requests.timeline_service_inventory import _direct_loan_events, _product_public_loans
    from tests.return_helpers import make_product

    request = make_hardware_request()
    product = request.items.get().product
    other_request = HardwareRequest.objects.create(makerspace=request.makerspace, requester=request.requester)
    HardwareRequestItem.objects.create(
        request=other_request, product=make_product(request.makerspace, "Another product"), requested_quantity=1,
    )
    related, unrelated = [
        PublicToolLoan.objects.create(
            makerspace=request.makerspace, request=row, requester=request.requester,
            source=PublicToolLoan.Source.ADMIN_DIRECT, target_type="direct", target_id=row.pk,
        )
        for row in (request, other_request)
    ]
    assert unrelated.checked_out_at >= related.checked_out_at
    loans = _product_public_loans(product, {}, 1)
    assert loans == [related]
    with django_assert_num_queries(0):
        event = _direct_loan_events(loans[0])[0]
    assert event["detail"]["requester"] == request.requester.email


def test_inventory_chain_reads_only_the_asset_links_needed_for_the_page(monkeypatch):
    from datetime import timedelta
    from unittest.mock import Mock

    from apps.hardware_requests import timeline_service_inventory as chain
    from apps.hardware_requests.models import HardwareRequestItemAsset
    from apps.inventory.models import InventoryAsset, TrackingMode

    row = make_hardware_request(HardwareRequest.Status.ISSUED)
    item = row.items.select_related("product").get()
    # All back: units still out are always shown, whatever the limit (B19-r2 F1).
    item.issued_quantity = item.returned_quantity = 4
    item.save(update_fields=["issued_quantity", "returned_quantity"])
    item.product.tracking_mode = TrackingMode.INDIVIDUAL
    item.product.save(update_fields=["tracking_mode"])
    links = []
    for index in range(4):
        asset = InventoryAsset.objects.create(
            makerspace=row.makerspace, product=item.product, asset_tag=f"chain-asset-{index}",
        )
        links.append(HardwareRequestItemAsset.objects.create(
            request_item=item, asset=asset, issued_at=row.created_at + timedelta(minutes=1 + index),
            returned_at=row.created_at + timedelta(minutes=11 + index), outcome="returned",
        ))
    make_event = Mock(wraps=chain._asset_link_event)
    monkeypatch.setattr(chain, "_asset_link_event", make_event)

    data = chain.build_inventory_chain_of_custody(item.product, limit=1)

    # B19 F4: a truncated chain keeps the newest events; it used to keep the oldest and hide the current holder.
    assert data["truncated"] is True
    assert [event["detail"]["asset_id"] for event in data["events"]] == [links[3].asset_id]
    assert [group["asset_id"] for group in data["asset_groups"]] == [links[3].asset_id]
    assert [call.args[1].pk for call in make_event.call_args_list] == [links[3].pk, links[2].pk]


def test_staff_queue_masks_contacts_and_contact_search_until_revealed():
    root = make_superadmin()
    row = make_hardware_request()
    row.requester_contact_email = "queue-private@example.test"
    row.save(update_fields=["requester_contact_email"])
    client = bearer_client(root)
    url = reverse("hardware_requests:pending-requests", args=[row.makerspace_id])

    listing = client.get(url)
    assert listing.status_code == 200
    data = listing.data["results"][0]
    assert (data["id"], data["requester_contact_email"]) == (row.pk, MASK)
    hidden = client.get(url, {"search": row.requester_contact_email})
    assert hidden.status_code == 200
    assert hidden.data["results"] == []

    pii_access.open_grant(root, row.makerspace, "Review loan queue contact details")
    shown = client.get(url, {"search": row.requester_contact_email})
    assert shown.status_code == 200
    assert [result["requester_contact_email"] for result in shown.data["results"]] == [row.requester_contact_email]


@pytest.mark.parametrize("field,date_input", [("created_before", "9999-12-31"), ("created_after", "20260101")])
def test_staff_queue_refuses_invalid_local_date_filters(field, date_input):
    row = make_hardware_request()
    response = bearer_client(make_superadmin()).get(
        reverse("hardware_requests:pending-requests", args=[row.makerspace_id]), {field: date_input},
    )
    assert response.status_code == 400
    assert response.data[field].code == "invalid"


def test_guest_pass_query_count_does_not_grow_for_unpriced_passes():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from apps.hardware_requests.direct_loan_guests import guest_pass_rows

    space, manager = _world("line-loans-guest-list")
    alice, bob = user("line-loans-guest-alice"), user("line-loans-guest-bob")
    guest_pass_issue.issue_staff_pass(manager, space, alice)
    with CaptureQueriesContext(connection) as one:
        first = guest_pass_rows(space)
    guest_pass_issue.issue_staff_pass(manager, space, bob)
    with CaptureQueriesContext(connection) as two:
        second = guest_pass_rows(space)
    assert [row.user.pk for row in first] == [alice.pk]
    assert {row.user.pk for row in second} == {alice.pk, bob.pk}
    assert len(one) == len(two)


def test_direct_issue_notice_uses_direct_issue_authority(monkeypatch):
    from types import SimpleNamespace
    from apps.accounts import rbac
    from apps.audit import services as audit
    from apps.hardware_requests.notification_loan_lifecycle import provenance_valid

    row = make_hardware_request()
    actor = make_superadmin()
    loan = PublicToolLoan.objects.create(
        makerspace=row.makerspace, request=row, requester=row.requester, source=PublicToolLoan.Source.ADMIN_DIRECT,
        target_type="direct", target_id=row.pk,
    )
    revision = "line-loans-provenance"
    receipt = audit.record(actor, "loan.lifecycle_confirmed", makerspace=row.makerspace, target=row,
                           meta={"loan_id": loan.pk, "source": loan.source, "event": "issued", "revision": revision})
    envelope = SimpleNamespace(
        event="issued", revision=revision, makerspace_id=row.makerspace_id,
        context={"loan_id": loan.pk, "loan_source": loan.source, "lifecycle_receipt_id": receipt.pk},
    )
    monkeypatch.setattr(rbac, "can", lambda user, action, space: (
        user.pk, action, space,
    ) == (actor.pk, rbac.Action.ISSUE_DIRECT_LOAN, row.makerspace_id))
    assert provenance_valid(envelope, row) is True


def test_contact_request_policy_uses_anonymous_borrower_even_with_staff_session():
    from apps.makerspaces.request_access import contact_requests_allowed
    from tests.groupings.test_eligibility_hooks import rule

    space = make_hardware_request().makerspace
    space.enabled_modules = sorted((set(space.enabled_modules or []) | {"request_workflow"}) - {
        "membership", "member_accounts",
    })
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    assert contact_requests_allowed(space)
    from tests.account_split.p1_helpers import staff
    manager, _ = staff(space, "line-loans-contact-manager", role="space_manager")
    rule(space, "loan", "staff")
    response = bearer_client(manager).post(
        reverse("hardware_requests:request-submit", args=[space.slug]), {}, format="json",
    )
    assert (response.status_code, response.data["code"]) == (403, "sign_in_required")


def test_blank_honeypot_values_do_not_return_fake_receipts():
    from apps.hardware_requests.public_request_views import _honeypot_filled

    assert _honeypot_filled({"website": None}) is False
    assert _honeypot_filled({"website": " "}) is False
    assert _honeypot_filled({"website": "automated entry"}) is True


def test_replay_claim_release_admits_tenant_before_writing(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from apps.hardware_requests import replay_claims

    rows = MagicMock()
    rows.values_list.return_value = [7]
    monkeypatch.setattr(replay_claims.ReplayCommand.objects, "filter", lambda **kwargs: rows)
    # The name in this module only: patching Django's own `atomic` breaks the fixtures that run at teardown.
    monkeypatch.setattr(replay_claims, "transaction", SimpleNamespace(atomic=nullcontext))
    calls = []
    monkeypatch.setattr(replay_claims, "lock_makerspaces", lambda ids, *, role: calls.append(("admit", ids, role)))
    rows.filter.return_value.update.side_effect = lambda **kwargs: calls.append(("release", kwargs["state"])) or 1
    assert replay_claims.release("command", "claim") == 1
    assert calls == [("admit", [7], "write"), ("release", "prepared")]


def test_contextual_and_reminder_operations_have_openapi_summaries():
    from apps.hardware_requests.contextual_equipment_views import ContextualSelfView, ContextualStaffView
    from apps.hardware_requests.cron_views import ReturnReminderCronView

    for view, expected in (
        (ContextualSelfView, "Propose equipment for yourself"),
        (ContextualStaffView, "Propose equipment for a borrower"),
        (ReturnReminderCronView, "Run return reminders"),
    ):
        schema = view.post.kwargs["schema"]()
        schema.method = "POST"
        schema.view = view()
        schema.view.request = None
        schema.view.kwargs = {}
        assert schema.get_summary() == expected


def test_direct_issue_email_snapshot_does_not_prove_an_unverified_mailbox():
    from types import SimpleNamespace
    from apps.hardware_requests.notifications_p2_email import proven_address

    row = make_hardware_request()
    borrower = row.requester
    borrower.email_verified_at = None
    borrower.save(update_fields=["email_verified_at"])
    row.requester_contact_email = borrower.email
    row.save(update_fields=["requester_contact_email"])
    PublicToolLoan.objects.create(
        makerspace=row.makerspace, request=row, requester=borrower, source=PublicToolLoan.Source.ADMIN_DIRECT,
        target_type="direct", target_id=row.pk,
    )
    envelope = SimpleNamespace(
        makerspace_id=row.makerspace_id, source_id=row.pk, source_kind="hardware.request",
        audience="requester", recipient_id=borrower.pk, recipient=borrower,
    )
    assert proven_address(envelope) is False
    borrower.email_verified_at = timezone.now()
    assert proven_address(envelope) is True


def test_charge_notice_does_not_resolve_an_accountability_id_in_another_tenant():
    from types import SimpleNamespace
    from apps.hardware_requests.models import RequesterAccountability
    from apps.hardware_requests.notifications_p2_requests import _charge_request_id

    row = make_hardware_request()
    other = make_hardware_request()
    issue = RequesterAccountability.objects.create(
        requester=row.requester, request=row, makerspace=row.makerspace,
        issue_type=RequesterAccountability.IssueType.DAMAGED, quantity=1,
        created_by=make_superadmin(),
    )
    charge = SimpleNamespace(subject_type="loan_damage", subject_id=issue.pk, makerspace_id=other.makerspace_id)
    assert _charge_request_id(charge) is None
    charge.makerspace_id = row.makerspace_id
    assert _charge_request_id(charge) == row.pk


def test_public_status_response_queries_only_the_public_projection(django_assert_num_queries):
    from apps.hardware_requests.public_status_views import RequestStatusView
    from apps.hardware_requests.serializers import PublicRequestStatusSerializer

    row = make_hardware_request()
    with django_assert_num_queries(2):
        found = RequestStatusView().get_queryset().get(public_token=row.public_token)
        data = PublicRequestStatusSerializer(found).data
    assert set(data) == {"status", "created_at", "items"}
    assert list(data["items"][0]) == ["product_name", "requested_quantity"]


def test_admin_requests_serialize_prefetched_issued_assets_without_extra_queries(django_assert_num_queries):
    from apps.hardware_requests.models import HardwareRequestItemAsset
    from apps.hardware_requests.serializers import AdminRequestItemSerializer
    from apps.hardware_requests.view_helpers import request_queryset
    from apps.inventory.models import InventoryAsset, TrackingMode

    row = make_hardware_request()
    item = row.items.select_related("product").get()
    item.product.tracking_mode = TrackingMode.INDIVIDUAL
    item.product.save(update_fields=["tracking_mode"])
    asset = InventoryAsset.objects.create(
        makerspace=row.makerspace, product=item.product, asset_tag="audit-issued-asset",
        status=InventoryAsset.Status.ISSUED,
    )
    HardwareRequestItemAsset.objects.create(request_item=item, asset=asset)
    prefetched = request_queryset().get(pk=row.pk).items.all()[0]
    with django_assert_num_queries(0):
        data = AdminRequestItemSerializer(prefetched).data
    assert [unit["asset_id"] for unit in data["issued_assets"]] == [asset.pk]


def test_public_request_keeps_hidden_event_equipment_indistinguishable_from_unknown_items():
    from rest_framework.test import APIClient
    from tests.accounts.account_factories import make_membership
    from tests.return_helpers import make_product, make_space

    space = make_space("line-loans-event-product")
    space.enabled_modules = sorted((set(space.enabled_modules or []) | {
        "request_workflow", "public_inventory", "membership", "member_accounts",
    }) - {"presence"})
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.public_site_enabled = space.public_inventory_enabled = True
    space.save(update_fields=["enabled_modules", "enabled_features", "public_site_enabled", "public_inventory_enabled"])
    borrower = user("line-loans-event-borrower")
    make_membership(borrower, space)
    hidden = make_product(space, "Hidden event equipment", event_only=True, is_public=False)
    visible = make_product(space, "Public event equipment", event_only=True)
    client = APIClient()
    client.force_authenticate(borrower)
    url = reverse("hardware_requests:request-submit", args=[space.slug])

    def submit(pk):
        return client.post(url, {"items": [{"product_id": pk, "quantity": 1}]}, format="json")

    hidden_result, absent = submit(hidden.pk), submit(2**63 - 1)
    assert (hidden_result.status_code, absent.status_code) == (400, 400)
    assert hidden_result.content == absent.content
    assert hidden_result.data["items"].code == "invalid"
    public = submit(visible.pk)
    assert (public.status_code, public.data["code"]) == (409, "event_only_product")


def test_public_checkout_keeps_hidden_event_equipment_concealed(monkeypatch):
    from apps.boxes.models import QrCode
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

    space, client, _, product, evidence, _ = handout_world(False, monkeypatch)
    type(product).objects.filter(pk=product.pk).update(is_public=False, event_only=True)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    response = client.post(reverse("hardware_requests:public-tool-checkout", args=[space.slug]), {
        "payload": qr.payload, "evidence_id": evidence.pk,
    }, format="json")
    assert (response.status_code, response.data["code"]) == (400, "tool_not_eligible")
    assert "products" not in response.data


def test_self_checkout_rechecks_presence_after_evidence_finalization(monkeypatch):
    from apps.boxes.models import QrCode
    from apps.hardware_requests import self_checkout_issue
    from apps.presence.services import end_session
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

    space, client, borrower, product, evidence, _ = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    stock = product.available_quantity
    consumption = evidence.consumption_state
    validate = self_checkout_issue.validate_evidence_upload

    def finalize_after_checkout_started(photo, *, label):
        result = validate(photo, label=label)
        end_session(borrower, space)
        return result

    monkeypatch.setattr(self_checkout_issue, "validate_evidence_upload", finalize_after_checkout_started)
    response = client.post(reverse("hardware_requests:public-tool-checkout", args=[space.slug]), {
        "payload": qr.payload, "evidence_id": evidence.pk,
    }, format="json")

    assert (response.status_code, response.data["code"]) == (403, "presence_required")
    product.refresh_from_db()
    evidence.refresh_from_db()
    assert (product.available_quantity, evidence.consumption_state) == (stock, consumption)
    assert not PublicToolLoan.objects.filter(makerspace=space).exists()


def test_restricted_borrower_has_the_same_return_checklist_on_both_routes(monkeypatch):
    from apps.boxes.models import QrCode
    from apps.hardware_requests.self_checkout_issue import checkout_tool
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
    from tests.test_public_self_checkout import member_client

    space, _, borrower, product, evidence, _ = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    loan = checkout_tool(space, borrower, qr.payload, evidence_id=evidence.pk)
    borrower.access_status = borrower.AccessStatus.RESTRICTED
    borrower.save(update_fields=["access_status"])
    client = member_client(borrower)
    checklist_url = reverse("hardware_requests:public-tool-checklist", args=[space.slug])
    return_url = reverse("hardware_requests:public-tool-return", args=[space.slug]) + "?checklist=true"

    dedicated = client.post(checklist_url, {"phase": "return", "payload": qr.payload}, format="json")
    inline = client.post(return_url, {"payload": qr.payload}, format="json")

    assert (dedicated.status_code, inline.status_code) == (200, 200)
    assert dedicated.data == inline.data == {"components": []}
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
