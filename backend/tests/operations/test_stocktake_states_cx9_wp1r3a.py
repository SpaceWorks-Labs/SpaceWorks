"""State/condition and blind-projection censuses over the real model choices."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryAsset
from apps.operations.models import StocktakeLedgerEntry, StocktakeLine, StocktakeSession
from apps.operations.serializers_stocktake import StocktakeLineSerializer, StocktakeSerializer
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.census_support_cx9_wp1r3a import audit_delta
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
TRANSITIONS = {"stocktake-count-lines": ({"draft", "counting"}, "Cannot add count lines after stocktake is completed."),
               "stocktake-complete": ({"counting"}, "Only counting stocktakes can be completed."),
               "stocktake-approve": ({"completed"}, "Only completed stocktakes can be approved."),
               "stocktake-apply-adjustments": ({"approved"}, "Only approved stocktakes can be applied.")}


def assert_line_skipped(response, line, audits):
    """A line that cannot be applied is left out and named; the rest of the count still applies."""
    assert response_pair(response) == (200, None)
    assert [(row["line_id"], row["reason"]) for row in response.data["skipped_lines"]] == [
        (line.pk, "Unknown stocktake condition cannot be applied.")]
    assert not StocktakeLedgerEntry.objects.filter(line=line).exists()
    assert audit_delta(audits) == ["stocktake.adjustments_applied"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_state_changing_route_against_every_real_session_status(native):
    from tests.operations.test_stocktake_roles_cx9_wp1r3a import WORKFLOW, LIVE
    expected = {name for name, method in LIVE if method == "POST" and (name, method) in WORKFLOW
                and name not in {"stocktakes", "stocktake-resolve-scan"}}
    assert set(TRANSITIONS) == expected
    space, client, objects = object_world(native)
    product = make_product(space)
    session = objects["stocktake"]
    for name, (allowed, message) in TRANSITIONS.items():
        for status in StocktakeSession.Status.values:
            with rolled_back():
                StocktakeSession.objects.filter(pk=session.pk).update(
                    status=status, variance_threshold=0, approval_required=True, started_by=None)
                if name != "stocktake-count-lines":
                    StocktakeLine.objects.create(stocktake=session, product=product,
                        expected_quantity=10, counted_quantity=8, variance_quantity=-2)
                body = {"product_id": product.pk, "counted_quantity": 8} if name.endswith("count-lines") else {}
                before, audits = snapshot(), AuditLog.objects.count()
                if status not in allowed:
                    with no_domain_writes():
                        response = send(client, "POST", reverse(name, args=[session.pk]), body)
                    # Wave D, CENSUS-D10-3 includes the count-line state guard.
                    assert response_pair(response) == (409, "invalid_transition")
                    assert response.data == {"detail": message, "code": "invalid_transition"}
                    assert response.data["detail"].code == "invalid_transition"
                    assert snapshot() == before
                    continue
                response = send(client, "POST", reverse(name, args=[session.pk]), body)
                assert response_pair(response) == (201 if name.endswith("count-lines") else 200, None)
                actions = {"stocktake-count-lines": "stocktake.line_counted", "stocktake-complete": "stocktake.completed",
                           "stocktake-approve": "stocktake.approved", "stocktake-apply-adjustments": "stocktake.adjustments_applied"}
                assert audit_delta(audits) == [actions[name]]
                saved = StocktakeSession.objects.get(pk=session.pk)
                assert saved.status == {"stocktake-count-lines": status, "stocktake-complete": "completed",
                                        "stocktake-approve": "approved", "stocktake-apply-adjustments": "applied"}[name]
                if name.endswith("adjustments"):
                    product.refresh_from_db()
                    assert (product.available_quantity, product.total_quantity) == (8, 8)
                    assert list(StocktakeLedgerEntry.objects.filter(stocktake=session).values_list("bucket", "delta")) == [("available", -2)]
                if name.endswith("count-lines"):
                    assert list(session.lines.values_list("expected_quantity", "counted_quantity", "variance_quantity")) == [(10, 8, -2)]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_product_count_condition_has_exact_apply_or_unknown_refusal(native):
    conditions = StocktakeLine.Condition.values
    assert set(conditions) == set(StocktakeLedgerEntry.Bucket.values) | {"unknown"}
    space, client, objects = object_world(native)
    session = objects["stocktake"]
    product = make_product(space, available_quantity=4, damaged_quantity=3, lost_quantity=2, total_quantity=9)
    for condition in conditions:
        with rolled_back():
            expected = {"available": 4, "damaged": 3, "lost": 2, "unknown": 0}[condition]
            StocktakeSession.objects.filter(pk=session.pk).update(status="approved", approval_required=False)
            line = StocktakeLine.objects.create(stocktake=session, product=product, condition=condition,
                expected_quantity=expected, counted_quantity=1, variance_quantity=1 - expected)
            before, audits = snapshot(), AuditLog.objects.count()
            url = reverse("stocktake-apply-adjustments", args=[session.pk])
            if condition == "unknown":
                assert_line_skipped(send(client, "POST", url), line, audits)
                continue
            response = send(client, "POST", url)
            assert response_pair(response) == (200, None)
            assert list(StocktakeLedgerEntry.objects.filter(line=line).values_list("bucket", "delta")) == [(condition, 1 - expected)]
            assert audit_delta(audits) == ["stocktake.adjustments_applied"]
            product.refresh_from_db()
            assert {key: getattr(product, key + "_quantity") for key in StocktakeLedgerEntry.Bucket.values} == {
                "available": 1 if condition == "available" else 4,
                "damaged": 1 if condition == "damaged" else 3,
                "lost": 1 if condition == "lost" else 2}
            assert product.total_quantity == 9 + 1 - expected


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_asset_count_census_refuses_every_unstocktakeable_status_without_lines(native):
    space, client, objects = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit")
    session = objects["stocktake"]
    for status in InventoryAsset.Status.values:
        with rolled_back():
            InventoryAsset.objects.filter(pk=asset.pk).update(status=status)
            before, audits = snapshot(), AuditLog.objects.count()
            body = {"asset_id": asset.pk, "counted_quantity": 1}
            if status not in {"available", "damaged", "lost"}:
                with no_domain_writes():
                    response = send(client, "POST", reverse("stocktake-count-lines", args=[session.pk]), body)
                assert response.status_code == 400
                assert response.data == {"asset_id": "Only available, damaged, or lost assets can be stocktaken."}
                assert snapshot() == before
            else:
                response = send(client, "POST", reverse("stocktake-count-lines", args=[session.pk]), body)
                assert response_pair(response) == (201, None)
                assert list(session.lines.values_list("asset_id", "expected_quantity", "variance_quantity")) == [
                    (asset.pk, int(status == "available"), 1 - int(status == "available"))]
                assert audit_delta(audits) == ["stocktake.line_counted"]


def test_blind_projection_census_covers_every_state_and_every_line_field():
    space, _, objects = object_world(False)
    session = objects["stocktake"]
    product = make_product(space)
    line = StocktakeLine.objects.create(stocktake=session, product=product, expected_quantity=10,
                                       counted_quantity=8, variance_quantity=-2)
    assert set(StocktakeLineSerializer().fields) == {"id", "product", "asset", "container", "expected_quantity",
        "counted_quantity", "variance_quantity", "condition", "notes"}
    for blind in (False, True):
        for status in StocktakeSession.Status.values:
            session.blind, session.status = blind, status
            session.save(update_fields=["blind", "status"])
            line = StocktakeLine.objects.select_related("stocktake").get(pk=line.pk)
            direct, nested = StocktakeLineSerializer(line).data, StocktakeSerializer(session).data["lines"][0]
            assert direct == nested
            hidden = blind and status in {"draft", "counting"}
            assert (direct["expected_quantity"], direct["variance_quantity"], direct["counted_quantity"]) == (
                None if hidden else 10, None if hidden else -2, 8)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_stocktakeable_asset_status_condition_and_count_has_exact_ledger(native):
    from itertools import product as combinations
    from apps.inventory import availability
    from apps.inventory.availability_assets import ASSET_QUANTITY_BUCKETS, ASSET_QUANTITY_FIELDS
    space, client, objects = object_world(native)
    session = objects["stocktake"]
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Applied unit")
    statuses = set(InventoryAsset.Status.values) & set(StocktakeLedgerEntry.Bucket.values)
    assert statuses == {"available", "damaged", "lost"}
    for old, condition, count in combinations(sorted(statuses), StocktakeLine.Condition.values, (0, 1)):
        with rolled_back():
            InventoryAsset.objects.filter(pk=asset.pk).update(status=old)
            product.refresh_from_db()
            availability.reconcile_individual_product_from_assets(product)
            StocktakeSession.objects.filter(pk=session.pk).update(status="approved", approval_required=False)
            # screens-02a-r2 F5: a missing unit's line carries the recorded status, whatever was picked.
            if count == 0:
                condition = old
            expected = int(old != "lost") if count == 0 else int(old == condition)
            line = StocktakeLine.objects.create(stocktake=session, asset=asset, condition=condition,
                expected_quantity=expected, counted_quantity=count, variance_quantity=count - expected)
            before, audits = snapshot(), AuditLog.objects.count()
            response = send(client, "POST", reverse("stocktake-apply-adjustments", args=[session.pk]))
            if condition == "unknown":
                assert_line_skipped(response, line, audits)
                assert InventoryAsset.objects.get(pk=asset.pk).status == old
                continue
            assert response_pair(response) == (200, None)
            new = "lost" if count == 0 else condition
            assert InventoryAsset.objects.get(pk=asset.pk).status == new
            product.refresh_from_db()
            assert {field: getattr(product, field) for field in ASSET_QUANTITY_FIELDS} == {
                field: int(ASSET_QUANTITY_BUCKETS[new] == field) for field in ASSET_QUANTITY_FIELDS}
            assert product.total_quantity == 1
            ledger = list(StocktakeLedgerEntry.objects.filter(line=line).values_list(
                "bucket", "delta", "old_asset_status", "new_asset_status"))
            assert sorted(ledger) == (sorted([(old, -1, old, new), (new, 1, old, new)]) if old != new else [])
            assert audit_delta(audits) == ["stocktake.adjustments_applied"]
