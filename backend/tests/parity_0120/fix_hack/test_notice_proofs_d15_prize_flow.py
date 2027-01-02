"""D15 (decision 626): real prize flow. Verifying a claim tells the winner `prize_claim_verified`; recording the payout tells
them `prize_payout_recorded`; a refused payout, which is not yet allowed, tells nobody."""
import pytest

from apps.events.judging.errors import ProgrammeError
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.collab_helpers import make_staff
from tests.hackmoney_local.helpers import world  # noqa: F401
from tests.hackmoney_local.prize_helpers import winning_award

from .test_payout_flows_db import claim_verified, pii_key, record  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def told(world, kind):
    return list(NotificationEnvelope.objects.filter(makerspace=world.space, event=kind).values_list("event", "recipient_id"))


def test_verifying_a_claim_and_recording_the_payout_tell_the_winner_once_and_a_refused_payout_none(world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    award, members = winning_award(world, second_member=False)
    with pytest.raises(ProgrammeError) as early:
        record(world, award, actor=world.manager)
    assert early.value.detail["code"] == "claim_not_verified"
    assert told(world, "prize_payout_recorded") == []
    checker = make_staff(world.space, username="d15-fin-checker")
    claim_verified(world, settings, award, members, verifier=checker)
    assert told(world, "prize_claim_verified") == [("prize_claim_verified", members[0])]
    record(world, award, actor=world.manager)
    assert told(world, "prize_payout_recorded") == [("prize_payout_recorded", members[0])]
    assert told(world, "prize_claim_verified") == [("prize_claim_verified", members[0])]
