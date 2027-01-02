"""Every mail kind is decided: late for seven days, or closed after six hours (database-free)."""
from apps.integrations import stale_pending
from tests.integrations.late_mail_kinds_support import CALLS, UNREADABLE, named_events, scanned, written_kinds
from tests.integrations.late_mail_scan import scan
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


def test_every_mail_call_whose_event_cannot_be_read_is_listed_with_its_events():
    unreadable = scanned()[1]
    assert dict(unreadable) == {site: CALLS.get(site, 1) for site in UNREADABLE}, (
        "Name the events of every unreadable mail call in UNREADABLE (and its number in CALLS), and drop "
        "entries whose call is gone or can be read now.")
    assert not named_events() - LATE - SHORT


def test_the_scan_sees_each_way_a_new_mail_can_be_written():
    sample = {
        "apps.a.names": 'HELD = "held_constant"\n',
        "apps.a.helper": (
            "def tell(to, *, kind):\n    dispatch_email(to_email=to, event=kind)\n"
            "def outer(to, what='by_default'):\n    tell(to, kind=what)\n"),
        "apps.a.mail": (
            "from .names import HELD\nfrom .helper import outer, tell\n"
            "def send(row, chosen):\n"
            '    direct_mail_unless_routed(event="routed_literal")\n'
            "    dispatch_email(event=HELD)\n"
            '    tell(row, kind="through_helper")\n'
            "    outer(row)\n"
            "    values = dict(to_email=row, event='built_values')\n"
            "def unreadable(row):\n    dispatch_email(event=row.event)\n"
            "def spread(values):\n    dispatch_email(**values)\n    dispatch_email(**values)\n"),
    }
    events, unreadable = scan(sample)
    assert events == {"routed_literal", "held_constant", "through_helper", "by_default", "built_values"}
    assert unreadable == {("apps.a.mail", "unreadable"): 1, ("apps.a.mail", "spread"): 2}
