"""B03 r2 F2 (decision 2254): an edit does not turn the speaker's ticked box into a hand grant. No database."""
from types import SimpleNamespace

import pytest

from apps.events.contributions import grant_sources as sources


@pytest.mark.parametrize("wanted,held,expected", [
    (None, False, ["edit_details"]), (None, True, ["check_in", "edit_details"]),
    (True, False, ["check_in", "edit_details"]), (False, True, ["edit_details"]),
])
def test_speaker_check_in_is_given_by_hand_only_on_purpose(monkeypatch, wanted, held, expected):
    monkeypatch.setattr(sources, "speaker_check_in", lambda _: True)
    existing = SimpleNamespace(permissions=["check_in"]) if held else None
    with sources.separate_check_in(wanted):
        assert sources._without_speaker_check_in(object(), ["check_in", "edit_details"], existing) == expected


def test_without_a_speaker_role_the_edit_is_stored_as_ticked(monkeypatch):
    monkeypatch.setattr(sources, "speaker_check_in", lambda _: False)
    assert sources._without_speaker_check_in(object(), ["check_in"], None) == ["check_in"]
