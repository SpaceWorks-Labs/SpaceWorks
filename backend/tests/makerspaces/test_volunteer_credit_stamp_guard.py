"""stamp_applied refuses a credit that is not available (typed 409 invalid_transition), writing nothing."""
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import _EXCEPTION_MAP
from apps.hardware_requests.workflow_errors import InvalidTransition
from apps.makerspaces.models import VolunteerCredit
from apps.makerspaces.volunteer_credit import stamp_applied
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db


def credit(space, member, **extra):
    return VolunteerCredit.objects.create(makerspace=space, member=member, kind="discount",
                                          amount=Decimal("5"), currency="usd", **extra)


def test_available_credit_is_stamped_used_with_its_audit():
    space, member = make_space("vc-ok"), make_user("vc-ok-m")
    row = credit(space, member)
    stamp_applied(None, space, [(row.pk, Decimal("5"))], None)
    row.refresh_from_db()
    assert (row.status, row.applied_amount) == ("used", Decimal("5"))
    assert AuditLog.objects.filter(action="membership.volunteer_credit_applied", target_id=str(row.pk)).count() == 1


@pytest.mark.parametrize("state", ["used", "void"])
def test_non_available_credit_is_refused_and_nothing_is_written(state):
    space, member = make_space("vc-" + state), make_user("vc-m-" + state)
    first = credit(space, member)
    spent = credit(space, member, status=state, applied_at=timezone.now(), applied_amount=Decimal("2"))
    before = AuditLog.objects.count()
    with pytest.raises(InvalidTransition) as refused:
        stamp_applied(None, space, [(first.pk, Decimal("5")), (spent.pk, Decimal("5"))], None)
    first.refresh_from_db()
    spent.refresh_from_db()
    assert first.status == "available" and first.applied_at is None  # the batch is all-or-nothing
    assert (spent.status, spent.applied_amount) == (state, Decimal("2"))
    assert AuditLog.objects.count() == before
    assert isinstance(refused.value, InvalidTransition)
    assert _EXCEPTION_MAP[InvalidTransition][:2] == (409, "invalid_transition")  # the global handler's typed 409
