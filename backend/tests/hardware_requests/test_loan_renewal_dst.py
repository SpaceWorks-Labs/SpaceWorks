"""Decision 627/680: a renewal adds N CALENDAR days in the space zone and keeps the local wall time."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from apps.hardware_requests import workflow
from apps.hardware_requests.models import PublicToolLoan
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db
NEW_YORK = ZoneInfo("America/New_York")


@pytest.mark.parametrize("label,due_local,days,expected_local", [
    ("spring forward", datetime(2027, 3, 13, 18, 0), 3, datetime(2027, 3, 16, 18, 0)),
    ("fall back", datetime(2027, 10, 30, 18, 0), 3, datetime(2027, 11, 2, 18, 0)),
    ("one day over spring", datetime(2027, 3, 13, 18, 0), 1, datetime(2027, 3, 14, 18, 0)),
    ("no change in the window", datetime(2027, 6, 1, 18, 0), 3, datetime(2027, 6, 4, 18, 0)),
])
def test_renewal_keeps_the_local_wall_time_across_a_dst_change(label, due_local, days, expected_local):
    due = due_local.replace(tzinfo=NEW_YORK).astimezone(timezone.utc)
    space, _, _, _, loan, policy, _ = setup_loan("renew-dst-" + label.replace(" ", "-"), due_at=due)
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    policy.loan_renewal_days = days
    policy.save(update_fields=["loan_renewal_days"])
    workflow.renew_loan(make_member("dst-manager-" + label.replace(" ", "-"), space), loan, staff=True)
    loan.refresh_from_db()
    assert loan.return_due_at.astimezone(NEW_YORK).replace(tzinfo=None) == expected_local, label
    assert PublicToolLoan.objects.get(request=loan).due_at == loan.return_due_at
