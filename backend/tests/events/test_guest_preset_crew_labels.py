"""B03 r5 F2 (decision 2299): a guest-list count that includes crew says so. Database-free."""
from types import SimpleNamespace

from apps.events import staff_list_guests


def labels(monkeypatch, crew):
    def aggregate(**expressions):
        return {key: crew.get(key, 0) if key.endswith("_crew") else 12 for key in expressions}

    monkeypatch.setattr(staff_list_guests.EventRegistration, "objects", SimpleNamespace(filter=lambda **k: None))
    monkeypatch.setattr(staff_list_guests, "feature_enabled", lambda *a: False)
    monkeypatch.setattr(staff_list_guests.unit_scope, "narrow",
                        lambda *a: SimpleNamespace(aggregate=aggregate))
    event = SimpleNamespace(pk=1, makerspace=None, makerspace_id=1)
    return {row["key"]: row["label"] for row in staff_list_guests.presets(event, None)}


def test_only_a_count_with_crew_in_it_says_so(monkeypatch):
    named = labels(monkeypatch, {"all_crew": 2, "attended_crew": 2})
    assert named["all"] == "Everyone, crew included" and named["attended"] == "Checked in, crew included"
    assert named["confirmed"] == "Confirmed"


def test_without_crew_the_labels_are_plain(monkeypatch):
    assert labels(monkeypatch, {})["attended"] == "Checked in"
