import json
from pathlib import Path

import pytest
from apps.card_designs.contrast import blend, colour_under, ratio, rgb, unreadable_layers

FIXTURE = Path(__file__).resolve().parents[3] / "apps/card_designs/fixtures/line_web_01_contrast.json"


@pytest.mark.parametrize("case", json.loads(FIXTURE.read_text(encoding="utf-8")), ids=lambda case: case["label"])
def test_studio_preflight_matches_publish(case):
    side = case["side"]
    layer = side["layers"][0]
    assert unreadable_layers(side) == ([layer["name"]] if case["fails"] else [])
    if case["ratio"] is None:
        return
    under = colour_under(side, 0)
    alpha = layer["opacity"] / 100
    if layer.get("highlight"):
        under = blend(under, rgb(layer["highlight"]["colour"]), alpha)
    colours = [layer["colour"], *(span["colour"] for span in layer.get("spans", []) if span.get("colour"))]
    assert min(ratio(blend(under, rgb(colour), alpha), under) for colour in colours) == pytest.approx(case["ratio"])
