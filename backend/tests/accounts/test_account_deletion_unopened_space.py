"""An account in a space that is being imported, or whose import was cancelled, gets a named blocker, not a 404
(servability L2)."""
import pytest

from apps.accounts import account_deletion as service
from apps.audit.models import AuditLog
from tests.accounts.test_account_deletion import actor, membership, proven  # noqa: F401 -- fixture
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("state", ["importing", "aborted"])
def test_the_space_is_named_and_the_account_stays(actor, state):  # noqa: F811
    space = make_space(f"unopened-{state}")
    membership(actor, space)
    type(space).objects.filter(pk=space.pk).update(lifecycle_state=state)
    req = proven(actor)

    named = [(row["code"], row["makerspace_id"]) for row in service.preview(req)["blockers"]]
    assert named == [("makerspace_gated", space.pk)]
    with pytest.raises(service.DeletionBlocked) as refused:
        service.request_deletion(req)

    assert refused.value.status_code == 409
    assert AuditLog.objects.filter(action="account.deletion_refused", actor=actor).exists()
    actor.refresh_from_db()
    assert actor.is_active


def test_an_opened_import_no_longer_blocks(actor):  # noqa: F811
    space = make_space("opened-import")
    membership(actor, space)
    type(space).objects.filter(pk=space.pk).update(lifecycle_state="active")
    assert service.preview(proven(actor))["deletable"]
