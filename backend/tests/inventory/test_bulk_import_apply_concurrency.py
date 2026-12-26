from threading import Barrier

import pytest
from django.db import connection, connections
from django.test.utils import CaptureQueriesContext

from apps.admin_api.bulk_import_apply import apply_import
from apps.inventory.models import InventoryProduct
from apps.makerspaces import limits
from apps.makerspaces.models import Makerspace
from tests.return_helpers import make_member, make_space
from tests.support.concurrency import _BoundedThreadPoolExecutor

pytestmark = pytest.mark.area_inventory


@pytest.fixture
def unlimited_import():
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    space = make_space("unlimited-bulk-import")
    space.resource_limit_overrides = {"products": None}
    space.save(update_fields=["resource_limit_overrides"])
    assert limits.resource_limit(space, "products") is None
    actor = make_member("unlimited-bulk-import-manager", space)
    return actor, space


def import_meter(actor, space, progress_callback=None):
    return apply_import(
        actor, space, [{"name": "Meter", "total_quantity": 1, "available_quantity": 1}], {},
        progress_callback=progress_callback,
    )


@pytest.mark.django_db(transaction=True)
def test_same_name_imports_in_unlimited_space_create_one_product(unlimited_import):
    actor, space = unlimited_import
    start = Barrier(2)

    def run_import():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
            start.wait(timeout=15)
            return import_meter(actor, space)
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(run_import) for _ in range(2)]
        results = [worker.result(timeout=30) for worker in workers]

    assert [(result["applied"], result["errors"]) for result in results] == [(True, []), (True, [])]
    assert sorted((result["created"], result["updated"]) for result in results) == [(0, 1), (1, 0)]
    assert InventoryProduct.objects.filter(makerspace=space, name="Meter").count() == 1


@pytest.mark.django_db
def test_unlimited_import_locks_makerspace_before_reading_product_names(unlimited_import):
    actor, space = unlimited_import
    with CaptureQueriesContext(connection) as captured:
        progress_at = []

        def progress(_current, _total):
            progress_at.append(len(captured.captured_queries))

        result = import_meter(actor, space, progress_callback=progress)

    assert (result["applied"], result["created"], result["updated"]) == (True, 1, 0)
    sql = [query["sql"] for query in captured.captured_queries]
    space_table = connection.ops.quote_name(Makerspace._meta.db_table)
    product_table = connection.ops.quote_name(InventoryProduct._meta.db_table)
    name_column = connection.ops.quote_name("name")
    locks = [index for index, statement in enumerate(sql)
             if f"FROM {space_table} " in statement and statement.endswith(f" FOR NO KEY UPDATE OF {space_table}")]
    # One lock call may read the row twice: once to admit the writer, once to return it.
    assert locks, sql
    # The preview reads names before reporting progress for this row.
    assert len(progress_at) == 1, sql
    apply_name_reads = [
        index for index, statement in enumerate(sql)
        if index >= progress_at[0] and statement.startswith("SELECT ")
        and f"FROM {product_table} " in statement and f"{product_table}.{name_column} IN (" in statement
    ]
    product_inserts = [index for index, statement in enumerate(sql)
                       if statement.startswith(f"INSERT INTO {product_table} ")]
    assert len(apply_name_reads) == 1, sql
    assert progress_at[0] <= locks[0] <= locks[-1] < apply_name_reads[0], sql
    assert product_inserts and all(locks[0] < index for index in product_inserts), sql
