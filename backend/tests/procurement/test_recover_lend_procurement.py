"""RECOVER-LEND (decision 1217): procurement cells CITE-AUDIT left uncovered.

* procurement-vendor-detail PATCH x every catalogue role, the live and the archived vendor, foreign == missing.
* to-buy-move-to-printing and to-buy-receipt-detail DELETE: a foreign row answers exactly like a missing one, with a
  home control that the same route answers with a non-404.
Refused roles send an INVALID body: a 400 would prove the route validated before it authorized.
"""
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.procurement import storage
from apps.procurement.models import ToBuyItem, ToBuyReceipt, Vendor
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.operations.route_support_cx11b_g4 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])


def vendor_url(space, vendor_pk):
    return f"/api/v1/procurement/makerspace/{space.pk}/vendors/{vendor_pk}"


def audit_actions(since):
    return [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[since:]
            if a != "notification.intent_created"]


@NATIVE
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_a_vendor_edit(role, native):
    space = live_space(f"rcl-vendor-{role.slug}"[:40], MODULE_KEYS)
    vendor = Vendor.objects.create(makerspace=space, name="Parts Ltd")
    actor = staff_account(space, f"rcl-vendor-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    # The hardware stream is held with EDIT_INVENTORY and the printing stream with MANAGE_PRINTING.
    allowed = may_act(role, rbac.Action.EDIT_INVENTORY) or may_act(role, rbac.Action.MANAGE_PRINTING)
    before, audits = snapshot(), AuditLog.objects.count()
    if allowed:
        response = client.patch(vendor_url(space, vendor.pk), {"website": "https://parts.example"}, format="json")
        assert response.status_code == 200, (role.slug, response.data)
        vendor.refresh_from_db()
        assert vendor.website == "https://parts.example"
        assert audit_actions(audits) == ["vendor.updated"]
        return
    response = client.patch(vendor_url(space, vendor.pk), {"email": "not-an-email"}, format="json")
    # The space resolves through ANY membership (a plain member included), so every caller without a stream action
    # is refused at the capability check: 403, never a 404 and never the body's 400.
    assert response_pair(response) == (403, "permission_denied"), (role.slug, response.data)
    assert snapshot() == before


@pytest.mark.parametrize("archived", [False, True], ids=["live", "archived"])
def test_a_vendor_can_be_edited_live_and_archived_and_the_archive_flag_round_trips(archived):
    space = live_space(f"rcl-vendor-state-{int(archived)}", MODULE_KEYS)
    manager = staff_account(space, f"rcl-vendor-sm-{int(archived)}", "space_manager")
    vendor = Vendor.objects.create(makerspace=space, name="Parts Ltd", is_archived=archived)
    client = client_for(manager, space, False)
    audits = AuditLog.objects.count()
    renamed = client.patch(vendor_url(space, vendor.pk), {"name": "Parts Inc"}, format="json")
    assert renamed.status_code == 200 and renamed.data["name"] == "Parts Inc"
    assert renamed.data["is_archived"] is archived  # an edit never flips the flag
    assert audit_actions(audits) == ["vendor.updated"]
    flipped = client.patch(vendor_url(space, vendor.pk), {"is_archived": not archived}, format="json")
    assert flipped.status_code == 200 and flipped.data["is_archived"] is (not archived)
    assert audit_actions(audits)[1:] == (["vendor.updated"] if archived else ["vendor.archived"])
    vendor.refresh_from_db()
    assert (vendor.name, vendor.is_archived) == ("Parts Inc", not archived)
    unchanged = AuditLog.objects.count()
    assert client.patch(vendor_url(space, vendor.pk), {"is_archived": not archived}, format="json").status_code == 200
    assert AuditLog.objects.count() == unchanged  # a no-op patch records nothing


def test_a_foreign_vendor_answers_exactly_like_a_missing_one_and_home_answers_200():
    space, other = live_space("rcl-vendor-home", MODULE_KEYS), live_space("rcl-vendor-away", MODULE_KEYS)
    home = Vendor.objects.create(makerspace=space, name="Home Parts")
    foreign = Vendor.objects.create(makerspace=other, name="Away Parts")
    manager = staff_account(space, "rcl-vendor-tenancy-sm", "space_manager")
    client = client_for(manager, space, False)
    before = snapshot()
    crossed = client.patch(vendor_url(other, foreign.pk), {"name": "Taken"}, format="json")
    via_home = client.patch(vendor_url(space, foreign.pk), {"name": "Taken"}, format="json")
    missing = client.patch(vendor_url(space, foreign.pk + 100000), {"name": "Taken"}, format="json")
    assert crossed.status_code == via_home.status_code == missing.status_code == 404
    assert via_home.data == missing.data
    assert snapshot() == before
    assert client.patch(vendor_url(space, home.pk), {"name": "Home Parts II"}, format="json").status_code == 200


def _printing_item(space, status="received"):
    return ToBuyItem.objects.create(makerspace=space, kind="printing", name="Printer", quantity=1, status=status)


def test_a_foreign_printing_purchase_answers_exactly_like_a_missing_one_and_home_moves():
    space, other = live_space("rcl-print-home", MODULE_KEYS), live_space("rcl-print-away", MODULE_KEYS)
    home, foreign = _printing_item(space), _printing_item(other)
    manager = staff_account(space, "rcl-print-sm", "space_manager")
    client = client_for(manager, space, False)
    body = {"target": "printer", "name": "Prusa MK4", "model": "MK4", "status": "active"}
    def move(pk):
        return reverse("procurement:to-buy-move-to-printing", args=[pk])
    before = snapshot()
    foreign_reply = client.post(move(foreign.pk), body, format="json")
    missing_reply = client.post(move(foreign.pk + 100000), body, format="json")
    assert foreign_reply.status_code == missing_reply.status_code == 404
    assert foreign_reply.json() == {"detail": "Not found.", "code": "not_found"}
    assert foreign_reply.content == missing_reply.content
    assert snapshot() == before
    foreign.refresh_from_db()
    assert (foreign.moved_to_inventory_at, foreign.resulting_machine_id) == (None, None)
    assert client.post(move(home.pk), body, format="json").status_code == 200  # the home control


def test_a_foreign_receipt_cannot_be_deleted_and_answers_exactly_like_a_missing_one(monkeypatch, django_capture_on_commit_callbacks):
    delete = Mock()
    monkeypatch.setattr(storage, "delete_object", delete)
    space, other = live_space("rcl-receipt-home", MODULE_KEYS), live_space("rcl-receipt-away", MODULE_KEYS)
    manager = staff_account(space, "rcl-receipt-sm", "space_manager")
    away_manager = staff_account(other, "rcl-receipt-away-sm", "space_manager")
    receipts = {}
    for owner, who in ((space, manager), (other, away_manager)):
        item = ToBuyItem.objects.create(makerspace=owner, kind="hardware", name="Crimp tool")
        receipts[owner.pk] = ToBuyReceipt.objects.create(
            to_buy_item=item, object_key=storage.receipt_object_key(owner.pk, "pdf"), uploaded_by=who)
    def url(pk):
        return reverse("procurement:to-buy-receipt-detail", args=[pk])
    client = client_for(manager, space, False)
    foreign = receipts[other.pk]
    before = snapshot()
    foreign_reply = client.delete(url(foreign.pk))
    missing_reply = client.delete(url(foreign.pk + 100000))
    assert foreign_reply.status_code == missing_reply.status_code == 404
    assert foreign_reply.data == missing_reply.data
    assert snapshot() == before and ToBuyReceipt.objects.filter(pk=foreign.pk).exists()
    delete.assert_not_called()
    with django_capture_on_commit_callbacks(execute=True):
        home_reply = client.delete(url(receipts[space.pk].pk))
    assert home_reply.status_code == 204  # the home control: the same route answers a non-404
    assert not ToBuyReceipt.objects.filter(pk=receipts[space.pk].pk).exists()


# ---- to-buy item delete and receipt writes x every role ----------------------------------------------------------------
def _hardware_item(space):
    return ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Crimp tool", quantity=2)


@NATIVE
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_to_delete_a_to_buy_item(role, native):
    space = live_space(f"rcl-tbd-{role.slug}"[:40], MODULE_KEYS)
    item = _hardware_item(space)
    actor = staff_account(space, f"rcl-tbd-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    before, audits = snapshot(), AuditLog.objects.count()
    response = client.delete(reverse("procurement:to-buy-detail", args=[item.pk]))
    if may_act(role, rbac.Action.EDIT_INVENTORY):  # the hardware stream is held with EDIT_INVENTORY
        assert response.status_code == 204, (role.slug, response.data)
        assert not ToBuyItem.objects.filter(pk=item.pk).exists()
        return
    assert (response.status_code, response.data.get("code")) == (
        (403, "permission_denied") if role.slug != "member" or native else (404, "not_found"))
    assert snapshot() == before and ToBuyItem.objects.filter(pk=item.pk).exists()
    assert AuditLog.objects.count() == audits


@NATIVE
@pytest.mark.parametrize("name", ["receipt-list", "receipt-detail"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_receipt_writes(role, name, native, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(storage, "finalize_receipt_upload",
                        lambda item, object_key: SimpleNamespace(size=19, content_type="application/pdf"))
    monkeypatch.setattr(storage, "delete_object", Mock())
    space = live_space(f"rcl-rcpt-{role.slug}-{name[8:12]}"[:40], MODULE_KEYS)
    item = _hardware_item(space)
    owner = staff_account(space, f"rcl-rcpt-owner-{role.slug}-{name[8:12]}"[:40], "space_manager")
    receipt = ToBuyReceipt.objects.create(to_buy_item=item, object_key=storage.receipt_object_key(space.pk, "pdf"),
                                          uploaded_by=owner)
    actor = staff_account(space, f"rcl-rcpt-actor-{role.slug}-{name[8:12]}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    if name == "receipt-list":
        call = lambda: client.post(reverse("procurement:to-buy-receipt-list", args=[item.pk]),  # noqa: E731
                                   {"object_key": storage.receipt_object_key(space.pk, "pdf")}, format="json")
    else:
        call = lambda: client.delete(reverse("procurement:to-buy-receipt-detail", args=[receipt.pk]))  # noqa: E731
    before = snapshot()
    response = call()
    if may_act(role, rbac.Action.EDIT_INVENTORY):
        assert response.status_code == (201 if name == "receipt-list" else 204), (role.slug, response.status_code)
        assert ToBuyReceipt.objects.filter(to_buy_item=item).count() == (2 if name == "receipt-list" else 0)
        return
    # No stream action at all: 403 (staff standing) or 404 (a plain web member). A holder of ANOTHER stream (the
    # printing stream here) keeps the 404 of the scope that hides this hardware row from them.
    other_stream = may_act(role, rbac.Action.MANAGE_PRINTING)
    expected = 404 if other_stream or (role.slug == "member" and not native) else 403
    assert response.status_code == expected, (role.slug, response.status_code)
    assert snapshot() == before and ToBuyReceipt.objects.filter(to_buy_item=item).count() == 1


def test_a_foreign_hardware_purchase_answers_a_move_to_inventory_exactly_like_a_missing_one_and_home_moves():
    from tests.test_procurement_move_to_inventory import create_payload, received_item
    space, other = live_space("rcl-inv-home", MODULE_KEYS), live_space("rcl-inv-away", MODULE_KEYS)
    home, foreign = received_item(space), received_item(other)
    client = client_for(staff_account(space, "rcl-inv-sm", "space_manager"), space, False)
    body = create_payload(name="Crimp tool", quantity=4)

    def move(pk):
        return reverse("procurement:to-buy-move-to-inventory", args=[pk])

    before = snapshot()
    foreign_reply = client.post(move(foreign.pk), body, format="json")
    missing_reply = client.post(move(foreign.pk + 100000), body, format="json")
    assert foreign_reply.status_code == missing_reply.status_code == 404
    assert foreign_reply.data == missing_reply.data
    assert snapshot() == before
    foreign.refresh_from_db()
    assert foreign.moved_to_inventory_at is None
    assert client.post(move(home.pk), body, format="json").status_code == 200  # the home control


@pytest.mark.parametrize(
    ("stock_lookup", "bypass_normalizer"),
    [
        pytest.param(True, False, id="normalizer-alone"),
        pytest.param(False, True, id="bare-lookup-alone"),
        pytest.param(True, True, id="both-defences-stubbed"),
    ],
)
def test_printing_move_404_defences_hide_the_stock_lookup_miss(monkeypatch, stock_lookup, bypass_normalizer):
    """Either the bare lookup (1225) or the DRF normalizer (1236) conceals the missing ID.

    HTTP admission conceals both IDs by itself. Exercise the independent view defences
    by taking just the missing-target shortcut out of the second pair of requests.
    The unpatched test above includes the successful home move required by rule 1215.
    """
    from django.shortcuts import get_object_or_404

    if stock_lookup:
        monkeypatch.setattr("apps.procurement.views_move._item_or_bare_404",
                            lambda queryset, pk: get_object_or_404(queryset, pk=pk))
    if bypass_normalizer:
        monkeypatch.setattr("apps.hardware_requests.exceptions.bare_lookup_miss", lambda response: response)

    space, other = live_space("rcl-twin-home", MODULE_KEYS), live_space("rcl-twin-away", MODULE_KEYS)
    foreign = _printing_item(other)
    client = client_for(staff_account(space, "rcl-twin-sm", "space_manager"), space, False)

    def move(pk):
        return client.post(reverse("procurement:to-buy-move-to-printing", args=[pk]), {}, format="json")

    foreign_reply = move(foreign.pk)
    missing_reply = move(foreign.pk + 100000)
    assert foreign_reply.status_code == missing_reply.status_code == 404
    assert foreign_reply.json() == missing_reply.json() == {"detail": "Not found.", "code": "not_found"}

    monkeypatch.setattr("apps.tenant_migration.middleware.tenant_target_absent", lambda *args: False)
    foreign_reply = move(foreign.pk)
    missing_reply = move(foreign.pk + 100000)
    assert foreign_reply.status_code == missing_reply.status_code == 404
    assert foreign_reply.json() == {"detail": "Not found.", "code": "not_found"}
    if stock_lookup and bypass_normalizer:
        assert missing_reply.json() == {"detail": "No ToBuyItem matches the given query.", "code": "not_found"}
        assert foreign_reply.content != missing_reply.content
    else:
        assert foreign_reply.content == missing_reply.content
