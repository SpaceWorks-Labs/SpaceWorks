"""Count-target registry: tenant substitutions, stale buckets and independent approval."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory import availability
from apps.inventory.models import InventoryAsset
from apps.operations.models import StocktakeLine, StocktakeSession
from apps.operations.serializers_stocktake import StocktakeLineInputSerializer
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_count_target_identifier_rejects_foreign_substitution_before_writes(native):
    from apps.boxes.models import Box
    fields = {name for name in StocktakeLineInputSerializer().fields if name.endswith("_id")}
    assert fields == {"product_id", "asset_id", "container_id"}
    space, client, objects = object_world(native)
    own = make_product(space)
    foreign_space = make_space("r3a-count-foreign")
    foreign_product = make_product(foreign_space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    foreign_asset = InventoryAsset.objects.create(makerspace=foreign_space, product=foreign_product, asset_tag="Foreign")
    foreign_box = Box.objects.create(makerspace=foreign_space, label="Foreign")
    targets = {"product_id": foreign_product.pk, "asset_id": foreign_asset.pk, "container_id": foreign_box.pk}
    session = objects["stocktake"]
    for field in fields:
        data = {"counted_quantity": 1, field: targets[field]}
        if field == "container_id":
            data["product_id"] = own.pk
        before = snapshot()
        with no_domain_writes():
            response = send(client, "POST", reverse("stocktake-count-lines", args=[session.pk]), data)
        assert response.status_code == 400
        assert response.data == ["Select a count target in this makerspace."]
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_stale_product_bucket_is_skipped_and_audited_while_fresh_lines_apply(native):
    from apps.accounts.models import User
    from apps.operations.models import StocktakeLedgerEntry
    space, client, objects = object_world(native)
    actor = User.objects.get(username="sx-real-object-manager")
    session = objects["stocktake"]
    first = make_product(space, name="Valid first line")
    target = make_product(space, name="Stale second line", total_quantity=9,
                          available_quantity=3, damaged_quantity=3, lost_quantity=3)
    buckets = tuple(StocktakeLedgerEntry.Bucket.values)
    assert set(buckets) == set(StocktakeLine.Condition.values) - {"unknown"}
    for bucket in buckets:
        with rolled_back():
            StocktakeSession.objects.filter(pk=session.pk).update(status="approved", approval_required=False)
            StocktakeLine.objects.create(stocktake=session, product=first,
                expected_quantity=10, counted_quantity=9, variance_quantity=-1)
            stale = StocktakeLine.objects.create(stocktake=session, product=target, condition=bucket,
                expected_quantity=3, counted_quantity=2, variance_quantity=-1)
            # A real availability writer changes this bucket after counting.
            target.refresh_from_db()
            deltas = {"delta_available": 0, "delta_damaged": 0, "delta_lost": 0, "delta_" + bucket: -1}
            availability.adjust_quantities(target, **deltas, reason="Intervening movement", actor=actor)
            response = send(client, "POST", reverse("stocktake-apply-adjustments", args=[session.pk]))
            assert response_pair(response) == (200, None)
            skips = [{"line_id": stale.pk, "code": "stale_count", "reason": "Stocktake line is stale; recount before applying."}]
            assert response.data["skipped_lines"] == skips
            assert response.data["status"] == "applied"
            assert AuditLog.objects.get(action="stocktake.adjustments_applied", target_id=str(session.pk)).meta["skipped_lines"] == skips
            assert list(StocktakeLedgerEntry.objects.filter(stocktake=session).values_list("product_id", "delta")) == [(first.pk, -1)]
            first.refresh_from_db()
            target.refresh_from_db()
            assert first.available_quantity == 9
            assert getattr(target, bucket + "_quantity") == 2


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_post_count_asset_status_is_rechecked_before_apply(native):
    space, client, objects = object_world(native)
    session = objects["stocktake"]
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Counted")
    for status in InventoryAsset.Status.values:
        if status == "available":
            continue  # unchanged status is the successful application census in the state suite
        with rolled_back():
            StocktakeSession.objects.filter(pk=session.pk).update(status="approved", approval_required=False)
            stale = StocktakeLine.objects.create(stocktake=session, asset=asset,
                expected_quantity=1, counted_quantity=0, variance_quantity=-1)
            InventoryAsset.objects.filter(pk=asset.pk).update(status=status)
            product.refresh_from_db()
            availability.reconcile_individual_product_from_assets(product)
            response = send(client, "POST", reverse("stocktake-apply-adjustments", args=[session.pk]))
            assert response_pair(response) == (200, None)
            code = "stale_count" if status in {"damaged", "lost"} else "asset_not_stocktakeable"
            assert [(entry["line_id"], entry["code"]) for entry in response.data["skipped_lines"]] == [(stale.pk, code)]
            assert response.data["status"] == "applied"
            asset.refresh_from_db()
            assert asset.status == status
            assert not stale.ledger_entries.exists()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_starter_or_any_counting_actor_cannot_approve_their_own_variance(native):
    from apps.accounts.models import User
    space, client, objects = object_world(native)
    actor = User.objects.get(username="sx-real-object-manager")
    other = staff_account(space, "r3a-independent-counter", "inventory_manager")
    session = objects["stocktake"]
    product = make_product(space)
    for relation in ("starter", "counter", "independent"):
        with rolled_back():
            StocktakeSession.objects.filter(pk=session.pk).update(status="completed", variance_threshold=0,
                approval_required=True, started_by=actor if relation == "starter" else other)
            StocktakeLine.objects.create(stocktake=session, product=product,
                expected_quantity=10, counted_quantity=8, variance_quantity=-2)
            if relation == "counter":
                from apps.audit.services import record
                record(actor, "stocktake.line_counted", makerspace=space, target=session)
            before, audits = snapshot(), AuditLog.objects.count()
            url = reverse("stocktake-approve", args=[session.pk])
            if relation == "independent":
                response = send(client, "POST", url)
                assert response_pair(response) == (200, None)
                saved = StocktakeSession.objects.get(pk=session.pk)
                assert (saved.status, saved.approved_by_id) == ("approved", actor.pk)
                assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["stocktake.approved"]
            else:
                with no_domain_writes():
                    response = send(client, "POST", url)
                assert response.status_code == 400
                assert response.data == ["A different approver must review a variance above the threshold."]
                assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_session_and_schedule_container_inputs_are_scoped_to_the_same_tenant(native):
    from apps.boxes.models import Box
    from apps.operations.serializers_stocktake import StocktakeCreateSerializer
    from apps.operations.views_stocktake_discipline import ScheduleSerializer
    from django.utils import timezone
    assert {name for name in StocktakeCreateSerializer().fields if name.endswith("_id")} == {"container_id"}
    assert "container" in ScheduleSerializer().fields
    space, client, _ = object_world(native)
    other = make_space("r3a-stock-scope-container")
    foreign = Box.objects.create(makerspace=other, label="Private")
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", reverse("stocktakes", args=[space.pk]), {"container_id": foreign.pk})
    assert response.status_code == 400
    assert response.data == ["Select a count target in this makerspace."]
    assert snapshot() == before
    with no_domain_writes():
        response = send(client, "POST", reverse("stocktake-schedules", args=[space.pk]), {
            "name": "Attempted", "interval_days": 30, "next_due": str(timezone.localdate()), "container": foreign.pk})
    # Decision 733/1084: a foreign related id answers the canonical 404, not a field-keyed 400.
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert snapshot() == before
