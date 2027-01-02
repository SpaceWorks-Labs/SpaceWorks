"""A queued events notice sends inside its job, so a failed send retries the job instead of being lost."""
from apps.events import feedback_notices
from apps.events.judging import payout_notices, prize_notices


def test_queued_notice_jobs_send_inside_the_job():
    for notice in (feedback_notices.send_survey_open, payout_notices.payout_recorded_notice,
                   prize_notices.send_prize_step):
        assert notice.__wrapped__.fanout_autonomous is True
