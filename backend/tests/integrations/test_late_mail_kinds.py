"""Every mail kind is decided: late for seven days, or closed after six hours (database-free)."""
from apps.integrations import stale_pending
from tests.integrations.late_mail_kinds_support import written_kinds
from tests.integrations.late_mail_short_kinds import SHORT

LATE = set(stale_pending.LASTING) | set(stale_pending.BOOKED)


def test_every_kind_the_app_can_write_is_classified():
    unknown = sorted(written_kinds() - LATE - SHORT)
    assert not unknown, (
        f"New mail kinds without a late-sending decision: {unknown}. Add each to tests/integrations/"
        "late_mail_short_kinds.py (closed after six hours), or to stale_pending.LASTING with why it is still "
        "true seven days later and a source that checks whether its subject is over.")


def test_no_kind_is_on_both_lists_and_none_is_stale():
    assert not LATE & SHORT
    assert not SHORT - written_kinds()
