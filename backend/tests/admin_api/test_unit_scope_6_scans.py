"""unit-scope-wider-6 F4: a scan history gives no account of another unit to staff limited to one unit.

A self-checkout writes the borrower as the scanner. The case marked `django_db` needs PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.boxes import scan_history
from tests.admin_api.unit_scope_3_support import A, ACTOR, limits, three  # noqa: F401

NEAR, FAR, BOSS = 4, 9, 5


class Rows(list):
    """The few queryset calls the helper makes, over a list."""

    def filter(self, request__isnull):
        return Rows(row for row in self if (row.requester is None) == request__isnull)

    def __or__(self, other):
        return Rows(row for row in self + other)

    def order_by(self, *fields):
        assert fields == ("-created_at", "-pk")
        return sorted(self, key=lambda row: row.created_at, reverse=True)


def _scan(pk, actor, requester=None):
    return NS(id=pk, pk=pk, actor_id=actor, requester=requester, context="issue", created_at=pk)


@pytest.fixture
def scans(limits, monkeypatch):  # noqa: F811
    """The own unit's checkout (1), whole-space staff without a loan (2), another unit's checkouts (3 and later)."""
    limits.qr = Rows([_scan(1, NEAR, NEAR), _scan(2, BOSS), _scan(3, FAR, FAR)])
    limits.box = Rows()
    for name in ("QrScanEvent", "BoxScan"):
        rows = "qr" if name == "QrScanEvent" else "box"
        monkeypatch.setattr(scan_history, name, NS(objects=NS(filter=lambda rows=rows, **kw: getattr(limits, rows))))

    def in_unit(rows, actor, space_id, lookup, action):
        assert (actor, space_id, lookup, action) == (ACTOR, 7, "request__requester_id", A.VIEW_INVENTORY)
        return Rows(row for row in rows if row.requester == NEAR)
    monkeypatch.setattr(scan_history, "narrow_user_queryset", in_unit)
    monkeypatch.setattr(scan_history, "visible_user_ids",
                        lambda actor, space_id, action: {NEAR} if action in limits.narrow else None)
    return limits


def _read(rows):
    return [(row["id"], row["actor"]) for row in rows]


@pytest.mark.parametrize("kind", ["product", "asset"])
def test_limited_staff_read_their_own_units_scans_and_those_outside_a_loan(scans, kind):
    assert _read(scan_history.qr_history(ACTOR, 7, kind, 1)) == [("qr-3", FAR), ("qr-2", BOSS), ("qr-1", NEAR)]
    scans.narrow = {A.VIEW_INVENTORY}
    assert _read(scan_history.qr_history(ACTOR, 7, kind, 1)) == [("qr-2", None), ("qr-1", NEAR)]


def test_other_units_scans_do_not_use_up_the_limit(scans):
    scans.qr += [_scan(pk, FAR, FAR) for pk in range(10, 20)]
    scans.narrow = {A.VIEW_INVENTORY}
    assert _read(scan_history.qr_history(ACTOR, 7, "product", 1, limit=2)) == [("qr-2", None), ("qr-1", NEAR)]


def test_a_box_keeps_its_staff_scans(scans):
    scans.box += [_scan(4, BOSS, FAR), _scan(5, ACTOR.pk, NEAR)]
    box = NS(id=1, makerspace_id=7)
    assert _read(scan_history.box_history(ACTOR, box)) == [
        ("box:5", ACTOR.pk), ("box:4", BOSS), ("qr:3", FAR), ("qr:2", BOSS), ("qr:1", NEAR)]
    scans.narrow = {A.VIEW_INVENTORY}
    assert _read(scan_history.box_history(ACTOR, box)) == [
        ("box:5", ACTOR.pk), ("box:4", None), ("qr:2", None), ("qr:1", NEAR)]


@pytest.mark.django_db(transaction=True)
def test_the_three_histories_hide_another_units_borrower():
    from apps.boxes.models import QrCode, QrScanEvent
    from apps.inventory.models import InventoryAsset
    from tests.return_helpers import make_issued_request, make_product
    world, lead, boss, unlimit = three("usw6-scans", modules=("containers", "public_inventory", "asset_units"))
    product = make_product(world.space)
    asset = InventoryAsset.objects.create(makerspace=world.space, product=product, asset_tag="USW6")
    loans = {}
    for member in (world.near, world.far):
        loans[member.pk] = make_issued_request(world.space, world.boss, [(product, 1)])
        loans[member.pk].requester = member.user
        loans[member.pk].save(update_fields=["requester"])
    box = loans[world.far.pk].assigned_box  # its issue scan by the boss belongs to the other unit's loan
    near, far, staff = world.near.user_id, world.far.user_id, world.boss.pk
    for kind, target, url in (
            ("product", product, reverse("admin-inventory-qr-history", kwargs={"pk": product.pk})),
            ("asset", asset, reverse("admin-inventory-asset-qr-history", kwargs={"pk": asset.pk})),
            ("box", box, reverse("container-history", kwargs={"pk": box.pk}))):
        code = QrCode.objects.create(makerspace=world.space, target_type=kind, target_id=target.pk)
        for member in (world.near, world.far):
            QrScanEvent.objects.create(makerspace=world.space, qr_code=code, actor=member.user,
                                       request=loans[member.pk], context="issue")
        QrScanEvent.objects.create(makerspace=world.space, qr_code=code, actor=world.boss, context="inventory_check")

        def actors(client, url=url):
            response = client.get(url)
            assert response.status_code == 200, response.content
            return [row["actor"] for row in response.json()["scans"]]
        issued = kind == "box"
        assert actors(boss) == [staff, far, near] + [staff] * issued
        assert actors(lead) == [None, near] + [None] * issued
    unlimit()
    assert actors(lead) == [staff, far, near, staff]
