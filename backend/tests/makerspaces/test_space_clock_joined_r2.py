"""The roster's "joined" filter cuts days at the space's own midnight."""
from datetime import datetime, timezone as dt_timezone

from apps.makerspaces.models import Makerspace


class _Recorder:
    def __init__(self):
        self.lookups = {}

    def filter(self, **lookups):
        self.lookups.update(lookups)
        return self


def test_the_joined_filter_cuts_the_day_at_the_spaces_midnight():
    from apps.admin_api.member_roster_filters import _more_roster_filters

    rows = _more_roster_filters(_Recorder(), {"joined_after": "2026-12-20", "joined_before": "2026-12-20"},
                                Makerspace(name="Lab", slug="lab", timezone="Asia/Kolkata"))
    assert rows.lookups["created_at__gte"] == datetime(2026, 12, 19, 18, 30, tzinfo=dt_timezone.utc)
    assert rows.lookups["created_at__lt"] == datetime(2026, 12, 20, 18, 30, tzinfo=dt_timezone.utc)
