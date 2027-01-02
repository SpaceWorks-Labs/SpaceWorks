"""DEEP-UX-3: an overdue loan row names its borrower's user id (for the member 360 link), except the
shared account-less principal, which is no one person and must never be linked as one."""

import pytest
from datetime import timedelta

from django.utils import timezone

from apps.operations.accountability import accountability_data
from tests.historic_anonymous import historic_principal
from tests.operations.test_anonymous_requester_isolation import _issued_request, _member, _product, _space

pytestmark = pytest.mark.django_db


def _overdue(request):
    request.return_due_at = timezone.now() - timedelta(days=2)
    request.save(update_fields=["return_due_at"])
    return request


def test_overdue_rows_link_a_person_but_never_the_account_less_principal():
    space = _space("dux3-overdue")
    product = _product(space)
    member = _member("dux3-borrower")
    named = _overdue(_issued_request(space, product, member))
    anonymous = _overdue(_issued_request(space, product, historic_principal(space), name="Ada", email="ada@example.test"))
    rows = {row["reference_id"]: row for row in accountability_data(space.id)["overdue"]}
    assert rows[named.id]["requester_id"] == member.id
    assert rows[anonymous.id]["requester_id"] is None
