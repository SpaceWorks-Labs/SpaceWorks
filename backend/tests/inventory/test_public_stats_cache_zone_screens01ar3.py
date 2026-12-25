"""screens-01a-r3 F2: the public numbers page is not served from the cache with an event's old zone (no database)."""
from datetime import UTC, datetime
from uuid import UUID

from apps.events.models import Event
from apps.inventory import public_stats_cache, public_stats_events
from apps.makerspaces import editions, platform, public_stats_settings
from apps.makerspaces.models import Makerspace


class Cards:
    """Answers `values_list` from unsaved events, so the key reads exactly the fields it names."""

    def __init__(self, *events):
        self.events = events

    def values_list(self, *names):
        return [tuple(None if name.startswith("series__") else getattr(event, name) for name in names) for event in self.events]


def _key(monkeypatch, **changes):
    values = {"pk": 7, "public_token": UUID(int=7), "title": "Night market", "timezone_name": "Asia/Kolkata",
              "starts_at": datetime(2027, 1, 15, 20, 30, tzinfo=UTC), "ends_at": datetime(2027, 1, 15, 22, 30, tzinfo=UTC)}
    monkeypatch.setattr(public_stats_events, "listed_upcoming", lambda _space: Cards(Event(**{**values, **changes})))
    monkeypatch.setattr(public_stats_settings, "read_config", lambda _space: {"sections": ["events"]})
    monkeypatch.setattr(editions, "public_surface_available", lambda _key: True)
    monkeypatch.setattr(platform, "module_enabled", lambda *_args: True)
    return public_stats_cache._key(Makerspace(pk=3, name="North", enabled_modules=["events"], enabled_features=[]))


def test_a_changed_event_zone_is_a_new_cache_key(monkeypatch):
    kolkata = _key(monkeypatch)
    assert _key(monkeypatch) == kolkata
    assert _key(monkeypatch, timezone_name="Europe/Berlin") != kolkata
