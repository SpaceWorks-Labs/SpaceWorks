"""A dumped event page lists only the people whose profile travels with it."""
from apps.tenant_migration.tenant_dump_stub_content import leave_out_stub_content


def test_a_person_without_a_profile_in_the_dump_leaves_the_team_section():
    guest = {"id": "c", "kind": "external", "display_name": "Guest"}
    team = {"type": "team", "payload": {"title": "", "entries": [
        {"id": "a", "kind": "member", "profile_id": 7}, {"id": "b", "kind": "member", "profile_id": 8}, guest]}}
    about = {"type": "about", "payload": {"markdown": "Hello"}}
    page = {"id": 1, "editorial_document": {"sections": [about, team]}}
    rows = {"makerspaces.MemberProfile": ({"id": 7},), "events.EventPage": (page, {"id": 2, "editorial_document": {}})}
    leave_out_stub_content(rows, {3}, {4})
    first, empty = rows["events.EventPage"]
    assert [entry["id"] for entry in first["editorial_document"]["sections"][1]["payload"]["entries"]] == ["a", "c"]
    assert first["editorial_document"]["sections"][0] == about and empty["editorial_document"] == {}
    assert len(team["payload"]["entries"]) == 3  # the captured row is not touched
