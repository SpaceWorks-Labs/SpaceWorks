"""These cases reuse the census request guard, so they need its rule for worlds built inside the test transaction."""
from tests.census.conftest import pytest_runtest_protocol  # noqa: F401
