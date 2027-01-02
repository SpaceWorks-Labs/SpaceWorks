"""Decision 2263c, without a database: the setup query leaves out the caller's own invitation."""
from apps.accounts.models import User
from apps.admin_api.views_setup_state import invitations_of_others


def test_the_callers_own_invitation_is_left_out():
    where = str(invitations_of_others(User(pk=77)).query).split("WHERE", 1)[1]
    assert "NOT" in where and '"accepted_by_id" = 77' in where and '"account_id" = 77' in where
    # An invitation nobody has accepted yet has no accepted_by: it must still count.
    assert '"accepted_by_id" IS NOT NULL' in where and '"revoked_at" IS NULL' in where
