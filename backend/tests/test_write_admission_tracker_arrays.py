"""An ARRAY literal's commas are part of one value (ci-51977956855: station operator leases)."""
from tests.write_admission_tracker import _split_top


def test_an_array_literal_is_one_value():
    row = "1, ARRAY['a','b']::varchar(64)[], NULL"
    assert list(_split_top(row)) == ["1", "ARRAY['a','b']::varchar(64)[]", "NULL"]
