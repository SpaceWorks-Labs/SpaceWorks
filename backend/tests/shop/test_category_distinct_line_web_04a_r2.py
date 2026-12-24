"""line-web-04a-r2 F9: the shop summary asks PostgreSQL for each category once, not one row per product.

Database-free: the query is compiled, never run.
"""

from apps.makerspaces.models import Makerspace
from apps.shop.public import public_category_rows


def test_the_category_query_is_distinct_and_unordered():
    sql = str(public_category_rows(Makerspace(id=7, slug="lab")).query)
    assert sql.startswith("SELECT DISTINCT")
    assert "ORDER BY" not in sql  # an ORDER BY column would join the DISTINCT and bring the duplicates back
