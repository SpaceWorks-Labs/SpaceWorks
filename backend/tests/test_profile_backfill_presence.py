"""The profile backfill turns a presence display's generation only where that write is admitted (CI part 5)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.makerspaces import account_profile
from apps.presence import signals
from apps.presence.models import PresenceSession
from apps.tenant_migration.models import SourceMigrationGate
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("frozen", [False, True])
def test_a_new_profile_of_a_checked_in_person(frozen, monkeypatch):
    space = make_space(f"presence-backfill-{int(frozen)}")
    user = make_member(f"presence-backfill-{int(frozen)}", space, membership_role="member", role=User.Role.REQUESTER)
    now = timezone.now()
    PresenceSession.objects.create(makerspace=space, member=user, account=user, started_at=now,
                                   expires_at=now + timedelta(hours=1), status="visiting")
    if frozen:
        SourceMigrationGate.objects.create(
            makerspace=space, state=SourceMigrationGate.State.QUIESCED, owner_id=SourceMigrationGate.new_owner_id(),
            heartbeat_at=now, lease_expires_at=now + timedelta(hours=1))
    locked, bumped, lock = set(), [], account_profile.lock_makerspaces

    def spy(ids, **kwargs):
        locked.update(ids)
        return lock(ids, **kwargs)

    monkeypatch.setattr(account_profile, "lock_makerspaces", spy)
    monkeypatch.setattr(signals, "bump_version", lambda pk: bumped.append((pk, pk in locked)))
    # The membership already has its legacy pointer, so nothing else takes this space's lock.
    monkeypatch.setattr(account_profile, "_open_spaces", lambda _user: set())
    account_profile.account_profile_for(user)
    assert bumped == ([] if frozen else [(space.pk, True)])
