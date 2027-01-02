"""Bulk renewal reminders read the term table once (backend-B05 F6)."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.makerspaces import member_register_bulk as bulk
from tests.makerspaces.l4_helpers import features_on, member, space_with_manager

pytestmark = pytest.mark.django_db(transaction=True)


def test_bulk_reminders_read_the_terms_once():
    makerspace, actor = space_with_manager("b05-bulk")
    features_on(makerspace, "register_bulk", "renewal_desk")
    ids = [member(f"b05-bulk-{index}", makerspace).pk for index in range(3)]
    with CaptureQueriesContext(connection) as queries:
        results = bulk.apply_bulk(actor, makerspace, "send_reminder", membership_ids=ids)
    assert [item["code"] for item in results] == ["not_due"] * 3
    assert sum('FROM "makerspaces_membershipterm"' in q["sql"] for q in queries.captured_queries) == 1
