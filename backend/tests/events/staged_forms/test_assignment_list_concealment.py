"""aud-security-3 LES-F2: another space's event and a missing one get the same 404 from the stage assignment list."""
import pytest

from apps.accounts.models import User
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import grant_staff_role
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _get(user, pk):
    return authenticated_client(user).get(f"/api/v1/admin/events/{pk}/stage-assignments/")


def test_foreign_and_missing_events_read_the_same_even_with_events_off_there(stage_env):
    env = stage_env
    other = Makerspace.objects.create(name="Elsewhere", slug="stage-elsewhere")
    outsider = User.objects.create_user(username="stage-outsider", account_kind="member")
    grant_staff_role(outsider, other)
    missing = _get(outsider, 99999999)
    foreign = _get(outsider, env.event.pk)
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content)
    assert missing.status_code == 404

    env.space.enabled_modules = [key for key in env.space.enabled_modules if key != "events"]
    env.space.save(update_fields=["enabled_modules"])
    switched_off = _get(outsider, env.event.pk)
    assert (switched_off.status_code, switched_off.content) == (404, missing.content)


def test_the_organizer_still_reads_the_list(stage_env):
    assert _get(stage_env.manager, stage_env.event.pk).status_code == 200
