"""aud-security-3-r6 F1 on a real database: paused and read-only spaces hold up only what is really open there."""
import pytest
from django.utils import timezone

from apps.accounts import account_deletion as service
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.space_controls import write_policy
from apps.space_controls.models import SpaceControlState
from tests.accounts import deletion_factories as make
from tests.accounts.test_account_deletion import actor, membership, proven  # noqa: F401 (actor is a fixture)
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def close(space, state):
    if state == "suspended":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")
    else:
        SpaceControlState.objects.update_or_create(makerspace=space, defaults={
            "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})


@pytest.mark.parametrize("state", ["suspended", "read_only"])
def test_nothing_open_the_check_and_the_request_both_say_yes(actor, state):  # noqa: F811
    space = make_space("paused-leave")
    membership(actor, space)
    close(space, state)
    req = proven(actor)
    assert service.preview(req)["deletable"]
    with write_policy.enforcing_read_only():
        assert service.request_deletion(req)["deleted_at"]
    assert MakerspaceMembership.objects.get(makerspace=space, user=actor).status == "revoked"


@pytest.mark.parametrize("state", ["suspended", "read_only"])
def test_a_loan_that_is_out_still_blocks_and_names_the_operator(actor, state):  # noqa: F811
    space = make_space("paused-loan")
    membership(actor, space)
    make.request(actor, space, "issued")
    close(space, state)
    req = proven(actor)
    checked = service.preview(req)["blockers"]
    with write_policy.enforcing_read_only(), pytest.raises(service.DeletionBlocked) as refusal:
        service.request_deletion(req)
    assert [row["code"] for row in checked] == [row["code"] for row in refusal.value.blockers] == ["active_loans"]
    assert "Ask the operator of this platform" in checked[0]["detail"]
