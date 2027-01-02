"""Real HTTP use of the shared factory; declared category bounds remain partial.

Category.slug has no serializer max_length, so these proofs do NOT close its
finite-bound enrollment failure or the universal complete-HTTP coverage join.
There is no hand-written input body: only the domain persistence/audit oracle.
"""
import pytest
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import Category
from tests.census.assertions_census_D07 import rollback_block
from tests.census.adapters.d01_factory import prepare, seeded_world
from tests.census.inventory_census_D01 import error_codes, operations
from tests.census.test_fields_census_D01 import expected_error

# transaction=True: the world is committed before any request, so no source-gate advisory lock taken while
# seeding is still held at dispatch (the census dispatch guard refuses that, decision 692).
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_inventory]
OPERATIONS = tuple(operation for operation in operations()
                   if operation.method in {"POST", "PATCH"} and operation.view_key in {
                       "apps.admin_api.views_categories.CategoryListCreateView",
                       "apps.admin_api.views_categories.CategoryDetailView"})


@pytest.fixture
def boundary_world():
    # Committed per test (transactional test case flushes afterwards); each case below still rolls back.
    return seeded_world()


def snapshot(space):
    return (list(Category.objects.filter(makerspace=space).order_by("pk").values()),
            tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True)))


def assert_saved(adapter, expected, response, previous, started):
    """Exact model row/defaults and one event, independent of response projections."""
    creating = adapter.operation.method == "POST"
    assert response.status_code == (201 if creating else 200)
    row = Category.objects.get(pk=response.data["id"], makerspace=adapter.world.space)
    previous_rows, previous_audits = previous
    if creating:
        expected_row = Category(makerspace=adapter.world.space, **expected)
        actual = Category.objects.values().get(pk=row.pk)
        assert actual == {
            **{field.attname: getattr(expected_row, field.attname)
               for field in Category._meta.concrete_fields
               if field.name not in {"id", "created_at", "updated_at"}},
            "id": row.pk, "created_at": row.created_at, "updated_at": row.updated_at}
        assert started <= row.created_at <= row.updated_at <= timezone.now()
        assert list(Category.objects.filter(makerspace=adapter.world.space).exclude(pk=row.pk)
                    .order_by("pk").values()) == previous_rows
        expected_rows = sorted([*previous_rows, actual], key=lambda value: value["id"])
    else:
        original = next(value for value in previous_rows if value["id"] == row.pk)
        expected_row = {**original, **expected, "updated_at": row.updated_at}
        assert Category.objects.values().get(pk=row.pk) == expected_row
        assert started <= row.updated_at <= timezone.now()
        expected_rows = [expected_row if value["id"] == row.pk else value for value in previous_rows]
    assert snapshot(adapter.world.space)[0] == expected_rows
    emitted = AuditLog.objects.exclude(pk__in=previous_audits).order_by("pk")
    assert list(emitted.values_list("action", "actor_id", "makerspace_id", "target_type", "target_id", "meta")) == [
        ("category.created" if creating else "category.updated", adapter.world.actor.pk,
         adapter.world.space.pk, "inventory.category", str(row.pk), {})]


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda operation: operation.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_factory_category_declared_boundaries_have_exact_http_rows_and_audits(
        operation, transport, boundary_world, django_capture_on_commit_callbacks):
    adapter = prepare(operation, boundary_world, transport=transport)
    cases = tuple(adapter.mutations())
    assert cases, "A declared boundary cannot silently disappear"
    for path, case, body in cases:
        # Each successful boundary starts from the same persisted world, avoiding
        # duplicate slug/conflicting-state failures caused by an earlier probe.
        # A harness block, not a domain transaction: sign-in commits its own account lock before the view, as it does live.
        with rollback_block():
            previous = snapshot(boundary_world.space)
            cache.clear()
            expected = adapter.validate(body).validated_data if case.code is None else None
            started = timezone.now()
            with django_capture_on_commit_callbacks(execute=False) as callbacks:
                response = adapter.send(body)
            if case.code is None:
                assert_saved(adapter, expected, response, previous, started)
            else:
                root = adapter.validate(adapter.body)
                assert response.status_code == 400, (operation.key, transport, path, case.label, response.data)
                assert error_codes(response.data) == expected_error(root, path, case.code)
                assert snapshot(boundary_world.space) == previous
                # Authentication observes activity before serializer validation:
                # channel_activity.py:97 and device_activity.py:38. These exact
                # cache callbacks do not create a category or a domain audit.
                expected_callback = (
                    ("apps.accounts.channel_activity", "_record_web_session_day.<locals>.<lambda>")
                    if transport == "browser" else
                    ("apps.accounts.device_activity", "record_device_activity.<locals>.remember"))
                assert [(callback.__module__, callback.__qualname__)
                        for callback in callbacks] == [expected_callback]
            transaction.set_rollback(True)


def test_factory_category_mounts_still_cover_create_and_update():
    assert {operation.method for operation in OPERATIONS} == {"POST", "PATCH"}
