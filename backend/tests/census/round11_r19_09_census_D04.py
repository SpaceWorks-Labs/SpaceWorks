"""Round 19 shard 09 (decisions 627, 760): events guest-pass re-window and the speaker history instant.

* ``guest_pass_event_changes._rewindow``  a moved event's pass runs from ``starts_at - 1 h`` to ``ends_at + return hours`` (ELAPSED offsets) and ``pass_date`` is the space-LOCAL date of
  ``valid_from`` (one microsecond before local midnight it is still the previous local day)
* ``speaker_history._occurred_at``        a speaker with a page session occurred at ``session start + (occurrence start - revision anchor)`` (an elapsed shift of an absolute instant),
  otherwise at the event start
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r19_world_census_D04 import DAY, EDGE, mk_world
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)


def rewindow(invoke, case, patch):
    from apps.events import guest_pass_event_changes as changes
    w = mk_world(case)
    start = case.bounds[0]
    patch.setattr(changes, "_keep", lambda guest_pass, event, why: False)  # the holder is neither checked in nor holding items: not the subject
    for starts_at, local_day in ((start + HOUR - EDGE, case.date - DAY), (start + HOUR, case.date)):  # valid_from = starts_at - 1h
        saved = []
        guest_pass = NS(pk=1, save=lambda update_fields: saved.append(tuple(update_fields)))
        event = NS(pk=1, makerspace=w.space, starts_at=starts_at, ends_at=starts_at + 2 * HOUR, equipment_return_hours=3)
        assert invoke(event, guest_pass) is True, case.name
        assert (guest_pass.valid_from, guest_pass.valid_until) == (starts_at - HOUR, starts_at + 5 * HOUR), (case.name, starts_at)
        assert guest_pass.pass_date == local_day and saved == [("valid_from", "valid_until", "pass_date")], (case.name, starts_at, guest_pass.pass_date)
    guest_pass = NS(pk=1, save=lambda update_fields: None)
    open_ended = NS(pk=1, makerspace=w.space, starts_at=start + HOUR, ends_at=None, equipment_return_hours=None)
    assert invoke(open_ended, guest_pass) is True and guest_pass.valid_until == start + HOUR, case.name  # no end, no buffer: the window closes at the start


def occurred_at(invoke, case, patch):
    from apps.events import website_revision_projection, website_visibility
    start, end = case.bounds
    anchor, session = start, start + 3 * HOUR
    page = NS(pk=7, released=True, published_revision_id=9, series_id=4,
              published_revision=NS(source_anchor_start=anchor))
    patch.setattr(website_visibility, "effective_page", lambda event: page)
    patch.setattr(website_revision_projection, "snapshot_sessions", lambda revision, public=False: [
        {"starts_at": (session + HOUR).isoformat(), "speakers": ["ada"]}, {"starts_at": session.isoformat(), "speakers": ["ada", "bob"]},
        {"starts_at": anchor.isoformat(), "speakers": ["bob"]}])
    for occurrence in (end, end + 7 * DAY):
        speaker = NS(section_id=3, section=NS(page_id=7, slug="ada"), event=NS(starts_at=occurrence, website_page=page, series_id=4))
        assert invoke(speaker) == session + (occurrence - anchor), (case.name, occurrence)  # earliest of her sessions, shifted by the elapsed move
    other_page = NS(section_id=3, section=NS(page_id=8, slug="ada"), event=NS(starts_at=end, website_page=page, series_id=4))
    assert invoke(other_page) == end, case.name  # a section of another page never links
    no_session = NS(section_id=3, section=NS(page_id=7, slug="zed"), event=NS(starts_at=end, website_page=page, series_id=4))
    assert invoke(no_session) == end, case.name
    no_section = NS(section_id=None, section=None, event=NS(starts_at=end))
    assert invoke(no_section) == end, case.name


_G, _S = key("events.guest_pass_event_changes", "_rewindow"), key("events.speaker_history", "_occurred_at")
CASES = {_G: callable_case(_G, rewindow), _S: callable_case(_S, occurred_at)}
DATABASE_CASES = {_G}
