"""D15 (decision 626): the five prize-step producers tell the winner once, with no second notice on a replay or a refusal."""
import pytest

from apps.events.judging.prize_notices import KINDS, prize_step_notice
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_notifications]


def told(event, kind):
    return list(NotificationEnvelope.objects.filter(makerspace=event.makerspace, event=kind,
        source_kind="events.prize_step").values_list("event", "recipient_id", "source_id"))


def test_each_prize_step_tells_the_winner_once_and_a_replay_or_unknown_step_none(django_capture_on_commit_callbacks, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    event = open_event(event_space("d15-prize-steps"))
    winner = account("d15-prize-winner")
    # prize_split_proposed (leader proposes a split), prize_claim_verified (organiser verifies payee details),
    # prize_forfeited (claim window closed), prize_recovery_opened (a paid prize was later corrected) and
    # prize_fulfilled (decision 628: a non-cash prize was recorded as handed over).
    kinds = ["prize_split_proposed", "prize_claim_verified", "prize_forfeited", "prize_recovery_opened", "prize_fulfilled",
             "prize_recovery_closed", "prize_claim_reopened", "prize_split_changed"]  # decision 2354: an earlier payment did not stand
    assert set(KINDS) == set(kinds)
    for number, kind in enumerate(kinds, 40):
        assert told(event, kind) == []
        with django_capture_on_commit_callbacks(execute=True):
            prize_step_notice(event, winner.pk, kind, number)
        assert told(event, kind) == [(kind, winner.pk, str(number))]
        with django_capture_on_commit_callbacks(execute=True):
            prize_step_notice(event, winner.pk, kind, number)  # the same step is deduplicated
        assert told(event, kind) == [(kind, winner.pk, str(number))]
    with pytest.raises(ValueError):
        prize_step_notice(event, winner.pk, "prize_unknown", 1)
    with django_capture_on_commit_callbacks(execute=True):
        prize_step_notice(event, None, "prize_forfeited", 99)  # a share with no member has nobody to tell
    assert told(event, "prize_forfeited") == [("prize_forfeited", winner.pk, "42")]
