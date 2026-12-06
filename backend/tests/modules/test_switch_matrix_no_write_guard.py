"""`_no_write` must stay strict on writes yet not trip sqlparse's token limit on huge reads."""
import pytest

from tests.modules.test_switch_matrix_objects_rest_support import _no_write


def _run(sql):
    calls = []
    _no_write(lambda *a: calls.append(a) or "ok", sql, (), False, None)
    return calls


def test_huge_select_is_admitted_without_token_limit():
    columns = ", ".join(f"c{i}" for i in range(20000))
    where = " OR ".join(f"x = {i}" for i in range(20000))
    assert _run(f"SELECT {columns} FROM t WHERE {where} FOR UPDATE") != []


@pytest.mark.parametrize("sql", [
    "INSERT INTO t VALUES (1)",
    "WITH w AS (DELETE FROM t RETURNING id) SELECT id FROM w",
    "SELECT 1; UPDATE t SET a = 1",
    "SELECT c FROM t /* x */ ; DROP TABLE t",
    "SELECT * INTO copy_t FROM t",
])
def test_writes_are_refused_even_after_a_huge_select(sql):
    padding = "SELECT " + ", ".join(f"c{i}" for i in range(20000)) + " FROM t; "
    for statement in (sql, padding + sql):
        with pytest.raises(AssertionError):
            _run(statement)


def test_row_lock_and_transaction_control_still_pass():
    assert _run("SELECT id FROM t FOR NO KEY UPDATE") != []
    assert _run("ROLLBACK") != []
