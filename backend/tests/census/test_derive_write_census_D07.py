"""D07: `d07_derive --write` never removes the row of a route that still exists without being told to."""
import json

import pytest

from tests.census.adapters import d07_derive as derive

ROW = [["all", ["manage_qr"]]]


@pytest.mark.parametrize("live,argv,code,kept", [
    (True, [], 1, True),
    (True, [derive.REMOVE_LIVE], 0, False),
    (False, [], 0, False),
])
def test_write_asks_before_removing_an_existing_routes_row(monkeypatch, tmp_path, capsys, live, argv, code, kept):
    table = tmp_path / "derived.json"
    table.write_text(json.dumps({"apps.x.View": {"POST": ROW}}), encoding="utf-8")
    monkeypatch.setattr(derive, "DATA", table)
    monkeypatch.setattr(derive, "derive", lambda: ({}, {("apps.x.View", "POST"): ["lost its check"]}))
    monkeypatch.setattr(derive, "hand_reviewed", set)
    monkeypatch.setattr(derive, "live_routes", lambda: {("apps.x.View", "POST")} if live else set())

    assert derive.main(["--write", *argv]) == code

    assert ("apps.x.View" in json.loads(table.read_text(encoding="utf-8"))) is kept
    assert "remove POST apps.x.View" in capsys.readouterr().out
