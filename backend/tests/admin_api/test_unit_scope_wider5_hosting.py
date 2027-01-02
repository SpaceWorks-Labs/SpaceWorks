"""unit-scope-wider-5 F5 (decision 2297): hosting usage screens hide whole-space money from limited staff."""
from apps.managed_hosting.limit_catalogue import reader_rows


def test_an_amount_row_keeps_its_limit_and_loses_the_total():
    amount = {"key": "payments_monthly_amount", "limit": 500, "used": None, "percent": 90.0, "level": "warning",
              "amounts": [{"currency": "INR", "used": "450"}]}
    count = {"key": "machines", "limit": 5, "used": 4, "percent": 80.0, "level": "warning"}
    hidden, kept = reader_rows([amount, count], False)
    assert (hidden["limit"], hidden["amounts"], hidden["percent"], hidden["level"]) == (500, None, None, "ok")
    assert kept == count
    assert reader_rows([amount], True) == [amount]
