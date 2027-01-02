"""GAP-MEMBER3C: a flushed global PII write fence must not leak into the next database test.

The H4 migration seeds the singleton `PiiGlobalWriteFence`; a `transaction=True` test truncates it on teardown. Any later
test that asks for the `db` fixture without a `django_db` marker (`tests/makerspaces/test_setup_areas.py` does) then failed
at its first mapped PII write with `pii write fence missing` (34 errors in `gm3x-7`). The order of these two tests is the
reproduction; `tests/conftest.py::ensure_global_pii_write_fence` now seeds the fence for every test that uses a DB fixture.
"""
import pytest

from apps.accounts.models import User
from apps.encryption.models import PiiGlobalWriteFence


@pytest.mark.django_db(transaction=True)
def test_a_transactional_test_flushes_every_table_when_it_ends():
    assert PiiGlobalWriteFence.objects.filter(pk=1).exists()


def test_the_next_test_that_only_requests_the_db_fixture_still_finds_the_fence_and_can_write_pii(db):
    assert PiiGlobalWriteFence.objects.filter(pk=1).exists()
    assert User.objects.create_user(username="gm3y-fence-twin", email="gm3y-fence-twin@example.test").pk
