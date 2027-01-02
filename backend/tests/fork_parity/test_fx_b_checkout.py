"""Cross-surface holder, borrower and retry checks."""

import pytest

from apps.accounts.models import User
from apps.boxes.models import QrCode
from apps.hardware_requests import direct_loan_workflow, self_checkout_issue
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
from apps.inventory.models import InventoryAsset, TrackingMode
from apps.makerspaces.models import MakerspaceMembership
from tests.fork_parity.test_fx_b_handover import accepted, assert_reply, desk  # noqa: F401
from tests.test_box_checkout_integrity import (
    checkout_payload, direct_payload, direct_url, eligible_member, make_box_qr, public_checkout_url,
)
from tests.test_issue import active_loans_url, authenticated_client, make_box, make_issue_evidence, make_product, make_space
from tests.test_request_workflow import public_submit_url

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def public_requests_without_integration_key(settings):
    settings.API_CLIENT_AUTH_REQUIRED = False


def product_qr(space, product):
    return QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)


@pytest.mark.parametrize("status", ["restricted", "suspended"])
@pytest.mark.parametrize("surface", ["public", "direct"])
def test_issue_refuses_standing_changed_after_admission(desk, monkeypatch, surface, status):
    space, staff, borrower = desk
    tool = make_product(space, public_self_checkout_enabled=True)
    qr = product_qr(space, tool)
    module = self_checkout_issue if surface == "public" else direct_loan_workflow
    validate = module.validate_evidence_upload

    def restrict_after_preflight(*args, **kwargs):
        finalized = validate(*args, **kwargs)
        User.objects.filter(pk=borrower.pk).update(access_status=status)
        return finalized

    monkeypatch.setattr(module, "validate_evidence_upload", restrict_after_preflight)
    if surface == "public":
        url = public_checkout_url(space)
        client = authenticated_client(borrower)
        payload = checkout_payload(space, borrower, qr.payload)
    else:
        url = direct_url(space)
        client = authenticated_client(staff)
        payload = direct_payload(space, borrower, items=[{"product_id": tool.pk, "quantity": 1}])
    assert_reply(client.post(url, payload, format="json"), 403, "requester_blocked")
    tool.refresh_from_db()
    assert (tool.issued_quantity, tool.available_quantity) == (0, 5)
    assert not PublicToolLoan.objects.exists()


@pytest.mark.parametrize("holder_state", ["accepted", "issued", "partially_returned"])
def test_reviewed_holder_refuses_public_qr_direct_qr_and_container_picker(desk, holder_state):
    space, staff, borrower = desk
    _product, holder, box = accepted(desk)
    HardwareRequest.objects.filter(pk=holder.pk).update(status=holder_state)
    contents = make_product(space, "Boxed tool", box=box, public_self_checkout_enabled=True)
    product_qr(space, contents)
    qr = make_box_qr(space, box)
    staff_client = authenticated_client(staff)
    for url, client, payload in (
        (public_checkout_url(space), authenticated_client(borrower), checkout_payload(space, borrower, qr.payload)),
        (direct_url(space), staff_client, direct_payload(space, borrower, qr_payloads=[qr.payload])),
        (direct_url(space), staff_client, direct_payload(space, borrower, container_id=box.pk)),
    ):
        assert_reply(client.post(url, payload, format="json"), 409, "box_unavailable")

    response = staff_client.post("/api/v1/admin/qr/resolve", {"payload": qr.payload}, format="json")
    assert_reply(response, 200)
    assert not {"checkout", "direct_handout"} & set(response.data["allowed_actions"])
    assert not PublicToolLoan.objects.filter(container=box).exists()

    HardwareRequest.objects.filter(pk=holder.pk).update(status=HardwareRequest.Status.RETURNED)
    assert_reply(authenticated_client(borrower).post(
        public_checkout_url(space), checkout_payload(space, borrower, qr.payload), format="json",
    ), 201)


@pytest.mark.parametrize(("surface", "reason"), [
    ("public", "child"), ("direct", "child"), ("public", "hidden"), ("public", "disabled"),
    ("public", "archived"), ("direct", "archived"), ("public", "no_qr"), ("direct", "no_qr"),
])
def test_box_checkout_refuses_any_ineligible_contents_without_moving_healthy_stock(desk, surface, reason):
    space, staff, borrower = desk
    box = make_box(space)
    box_qr = make_box_qr(space, box)
    good = make_product(space, "Good contents", box=box, public_self_checkout_enabled=True)
    product_qr(space, good)
    if reason == "child":
        child = make_box(space, "Child box")
        type(box).objects.filter(pk=child.pk).update(parent=box)
        blocked = make_product(space, "Nested", box=child, public_self_checkout_enabled=True)
        product_qr(space, blocked)
    else:
        blocked = make_product(
            space, "Tracked contents", tracking_mode=TrackingMode.INDIVIDUAL,
            total_quantity=1, available_quantity=1, public_self_checkout_enabled=True,
            is_archived=(reason == "archived"), is_public=(reason != "hidden"),
        )
        asset = InventoryAsset.objects.create(makerspace=space, product=blocked, box=box, asset_tag="Blocked unit",
                                               public_self_checkout_enabled=(reason != "disabled"))
        if reason != "no_qr":
            QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.ASSET, target_id=asset.pk)

    if surface == "public":
        client = authenticated_client(borrower)
        url = public_checkout_url(space)
        payload = checkout_payload(space, borrower, box_qr.payload)
    else:
        client = authenticated_client(staff)
        url = direct_url(space)
        payload = direct_payload(space, borrower, qr_payloads=[box_qr.payload])
    assert_reply(client.post(url, payload, format="json"), 400, "box_contents_ineligible")
    good.refresh_from_db()
    blocked.refresh_from_db()
    assert good.issued_quantity == blocked.issued_quantity == 0
    assert not InventoryAsset.objects.exclude(status=InventoryAsset.Status.AVAILABLE).exists()
    assert not PublicToolLoan.objects.exists()


def test_scanner_contents_action_follows_container_module(desk):
    space, staff, _borrower = desk
    qr = make_box_qr(space, make_box(space))
    client = authenticated_client(staff)
    payload = {"payload": qr.payload}
    response = client.post("/api/v1/admin/qr/resolve", payload, format="json")
    assert_reply(response, 200)
    assert "contents" in response.data["allowed_actions"]
    space.enabled_modules = [module for module in space.enabled_modules if module != "containers"]
    space.save(update_fields=["enabled_modules"])
    response = client.post("/api/v1/admin/qr/resolve", payload, format="json")
    assert_reply(response, 200)
    assert "contents" not in response.data["allowed_actions"]


def test_active_loans_queue_excludes_both_kinds_of_qr_loan(desk):
    space, staff, borrower = desk
    _product, reviewed, _box = accepted(desk)
    HardwareRequest.objects.filter(pk=reviewed.pk).update(status=HardwareRequest.Status.ISSUED)
    for source in PublicToolLoan.Source.values:
        backing = HardwareRequest.objects.create(makerspace=space, requester=borrower,
                                                 requester_username=borrower.username, status=HardwareRequest.Status.ISSUED)
        PublicToolLoan.objects.create(makerspace=space, request=backing, requester=borrower, source=source,
                                      target_type="product", target_id=1, target_label=source)
    response = authenticated_client(staff).get(active_loans_url(space))
    assert_reply(response, 200)
    assert [item["id"] for item in response.data["results"]] == [reviewed.pk]


def test_signed_submit_key_replays_and_is_scoped_to_actor_and_tenant(desk):
    space, _staff, borrower = desk
    product = make_product(space)
    client = authenticated_client(borrower)
    data = {"items": [{"product_id": product.pk, "quantity": 1}]}
    options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "fork-submit-001"}
    first = client.post(public_submit_url(space), data, **options)
    second = client.post(public_submit_url(space), data, **options)
    assert_reply(first, 201)
    assert_reply(second, 201)
    assert second.data == first.data
    assert_reply(client.post(public_submit_url(space), {**data, "requested_for": "Changed"}, **options),
                 409, "idempotency_key_reused")
    assert HardwareRequest.objects.filter(makerspace=space).count() == 1
    another = eligible_member(space, "another")
    third = authenticated_client(another).post(public_submit_url(space), data, **options)
    assert_reply(third, 201)
    assert third.data["public_token"] != first.data["public_token"]

    another_space = make_space("fork-another-space")
    other_product = make_product(another_space)
    MakerspaceMembership.objects.create(
        user=borrower, makerspace=another_space, role=MakerspaceMembership.Role.CUSTOM,
        assigned_role=another_space.roles.get(slug="member"),
    )
    from tests.p3_fixbe_helpers import staff_presence
    staff_presence(borrower, another_space, 60)
    fourth = client.post(public_submit_url(another_space),
                         {"items": [{"product_id": other_product.pk, "quantity": 1}]}, **options)
    assert_reply(fourth, 201)
    assert fourth.data["public_token"] != first.data["public_token"]


def test_direct_handout_workflow_replays_without_consuming_a_fresh_photo(desk):
    space, staff, borrower = desk
    product = make_product(space)
    arguments = dict(borrower=borrower, remark="Desk", qr_payloads=[],
                     items=[{"product_id": product.pk, "quantity": 1}], idempotency_key="fork-direct-001")
    first = direct_loan_workflow.issue_direct_loan(
        space, staff, evidence_id=make_issue_evidence(space, staff).pk, **arguments,
    )
    new_photo = make_issue_evidence(space, staff)
    replay = direct_loan_workflow.issue_direct_loan(space, staff, evidence_id=new_photo.pk, **arguments)
    assert replay.pk == first.pk
    with pytest.raises(IdempotencyKeyReused) as raised:
        direct_loan_workflow.issue_direct_loan(space, staff, evidence_id=new_photo.pk,
                                              **{**arguments, "remark": "Changed"})
    assert (raised.value.status_code, raised.value.detail["code"]) == (409, "idempotency_key_reused")
    assert PublicToolLoan.objects.count() == 1
    assert not HardwareRequest.objects.filter(issue_evidence=new_photo).exists()


def test_direct_handout_header_replays_and_refuses_changed_intent(desk):
    space, staff, borrower = desk
    product = make_product(space)
    client = authenticated_client(staff)
    options = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "fork-direct-http"}
    items = [{"product_id": product.pk, "quantity": 1}]
    first_body = direct_payload(space, borrower, items=items)
    replay_body = direct_payload(space, borrower, items=items)
    first = client.post(direct_url(space), first_body, **options)
    replay = client.post(direct_url(space), replay_body, **options)
    assert_reply(first, 201)
    assert_reply(replay, 201)
    assert first.data["id"] == replay.data["id"]
    assert_reply(client.post(direct_url(space), {**replay_body, "remark": "Changed"}, **options),
                 409, "idempotency_key_reused")
    assert PublicToolLoan.objects.count() == 1
    assert not HardwareRequest.objects.filter(issue_evidence_id=replay_body["evidence_id"]).exists()
