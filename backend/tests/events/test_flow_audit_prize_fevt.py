"""Flow audit 1.0.0 (lane FLOW-EVENTS): a prize that a published result awards cannot be edited out from under it."""

import pytest

from apps.events.judging.definitions_workflow import save_definition
from apps.events.judging.errors import ProgrammeError
from apps.events.judging.models_definitions import HackathonPrize
from tests.hackmoney_local.helpers import command, world  # noqa: F401
from tests.hackmoney_local.prize_helpers import winning_award

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def pii_key(settings):
    from cryptography.fernet import Fernet
    settings.PII_KEY_BROKER = "local"
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.PII_SEARCH_HASH_KEY = ""
    from apps.encryption.cache import dek_cache
    dek_cache.clear()


def _edit(world, prize, **data):
    return save_definition(world.event.pk, actor=world.manager, kind="prizes", object_id=prize.pk,
                           data=command(prize.version, **data))


def test_award_slots_cannot_drop_below_an_awarded_rank(world):
    # Matrix: prize.award_count x (result published with ranks 1 and 2 awarded).
    from apps.events.judging.models_results import EventAward
    award, _members = winning_award(world, second_member=False)
    prize = HackathonPrize.objects.get(pk=award.prize_id)
    _edit(world, prize, award_count=3)
    prize.refresh_from_db()
    EventAward.objects.create(result=award.result, prize=prize, prize_name=prize.name, rank=2,
                              submission_snapshot_id=world.snapshots[1])
    with pytest.raises(ProgrammeError) as locked:
        _edit(world, prize, award_count=1)
    assert locked.value.status_code == 409 and locked.value.detail["code"] == "prize_locked"
    _edit(world, prize, award_count=2)


def test_prize_track_is_fixed_once_awarded(world):
    # Matrix: prize.track x (result published).
    from apps.events.judging.models_definitions import HackathonTrack
    award, _members = winning_award(world, second_member=False)
    prize = HackathonPrize.objects.get(pk=award.prize_id)
    other = HackathonTrack.objects.create(event=world.event, name="Other track")
    with pytest.raises(ProgrammeError) as locked:
        _edit(world, prize, track_id=other.pk)
    assert locked.value.status_code == 409 and locked.value.detail["code"] == "prize_locked"


def test_stub_prize_award_guard_lets_the_bad_edit_through(world, monkeypatch):
    from apps.events.judging.models_definitions import HackathonTrack
    award, _members = winning_award(world, second_member=False)
    prize = HackathonPrize.objects.get(pk=award.prize_id)
    other = HackathonTrack.objects.create(event=world.event, name="Stub track")
    monkeypatch.setattr("apps.events.judging.definitions_workflow._guard_prize_awards", lambda *a, **k: None)
    _edit(world, prize, track_id=other.pk)
    prize.refresh_from_db()
    assert prize.track_id == other.pk
