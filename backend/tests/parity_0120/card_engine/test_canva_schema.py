"""Card Studio Canva foundation (plan CARD-STUDIO-CANVA 2.0): every new optional key is accepted on its kinds and refused
elsewhere, bounded, sparse; old documents normalise exactly as before; the colour-path registry matches the validators;
the lane stubs and URL hooks exist with their fixed names."""
import ast
import importlib
import importlib.util
import inspect
import json
from pathlib import Path

import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs import layout_canva
from apps.card_designs.layout import normalize_document
from apps.card_designs.rendering import RenderContext, render_pdf

from .conftest import document, layer, png, uid

APP = Path(layout_canva.__file__).parent
FIXTURES = APP / "fixtures"
LEGACY = json.loads((FIXTURES / "canva_legacy_docs.json").read_text(encoding="utf-8"))["cases"]


FACES = ("front", "back")  # decision 962: every per-side key validates on the back exactly as on the front


def clean(layers, face="front", **top):
    doc = document([] if face == "back" else layers, **top)
    if face == "back":
        doc = {**doc, "back_enabled": True, "back": {"layers": layers}}
    return normalize_document(doc, check_contrast=False)


def one(row, face="front", **top):
    return clean([row], face, **top)[face]["layers"][0]


def refused(layers, face="front", **top):
    with pytest.raises(ValidationError):
        clean(layers, face, **top)


def text(**extra):
    return layer("text", 3, 3, 40, 10, **{"text": "Hello", **extra})


def field(**extra):
    return layer("data_field", 3, 3, 40, 10, field="name", **extra)


def image(**extra):
    return layer("image", 3, 3, 20, 20, asset_id=uid(), **extra)


def photo(**extra):
    return layer("photo", 3, 3, 20, 25, **extra)


def logo(**extra):
    return layer("logo", 3, 3, 12, 12, **extra)


def icon(**extra):
    return layer("icon", 3, 3, 10, 10, icon="star", **extra)


def shape(**extra):
    return layer("shape", 3, 3, 30, 20, **{"shape": "rect", "fill": "#E7F3F1", **extra})


def line(**extra):
    return layer("shape", 3, 3, 30, 4, shape="line", stroke="#142C2A", fill=None, **extra)


def band(**extra):
    return layer("band", 0, 0, 53, 12, **extra)


def qr(**extra):
    return layer("verify_qr", 3, 3, 20, 20, **extra)


PATTERN = {"kind": "dots", "colour": "#006e63", "scale_mm": 4}
ADJUST = {"brightness_pct": 120, "contrast_pct": 90, "saturation_pct": 150, "blur_mm": 0.5}
KITCHEN_SINK = [
    text(text_case="title", curve_deg=-45, hollow=True, spans=[{"text": "Hi ", "text_case": "upper"}, {"text": "there"}]),
    field(text_case="lower"), image(adjust=ADJUST, alt="A logo", filter="duotone"), photo(adjust=ADJUST, alt="A person"),
    logo(alt="Space logo", flip_x=True, flip_y=True), icon(alt="Star"),
    line(arrow="both", dash="dotted"), shape(shape="bracket", pattern=PATTERN), shape(shape="ring"),
    band(fill_gradient={"type": "linear", "angle_deg": 90, "stops": [{"colour": "#006E63", "at": 0, "alpha_pct": 100},
                                                                     {"colour": "#142C2A", "at": 100}]},
         pattern={**PATTERN, "kind": "lines", "angle_deg": 45}, flip_x=True),
]


# --- accepted on their kinds ------------------------------------------------------------------------------------

@pytest.mark.parametrize("row,key,value", [
    (text, "text_case", "upper"), (text, "text_case", "lower"), (text, "text_case", "title"), (field, "text_case", "title"),
    (text, "curve_deg", 90), (text, "curve_deg", -270), (field, "curve_deg", 270),
    (text, "hollow", True), (field, "hollow", True),
    (image, "adjust", {"brightness_pct": 150}), (photo, "adjust", {"blur_mm": 4}),
    (image, "alt", "A picture"), (photo, "alt", "A person"), (logo, "alt", "The logo"), (icon, "alt", "A star"),
    (image, "filter", "grey"), (logo, "flip_x", True), (logo, "flip_y", True), (band, "flip_x", True), (band, "flip_y", True),
    (line, "arrow", "start"), (line, "arrow", "end"), (line, "arrow", "both"), (line, "dash", "dashed"),
    (line, "dash", "dotted"), (shape, "pattern", PATTERN), (band, "pattern", PATTERN),
])
@pytest.mark.parametrize("face", FACES)
def test_a_new_key_is_accepted_on_its_kind(row, key, value, face):
    out = one(row(**{key: value}), face)
    assert key in out


def test_bracket_and_ring_are_shapes():
    assert one(shape(shape="bracket", flip_x=True))["shape"] == "bracket"
    assert one(shape(shape="ring", stroke="#142C2A", stroke_mm=1))["shape"] == "ring"


def test_a_band_takes_a_gradient_and_a_shape_still_does():
    gradient = {"type": "linear", "angle_deg": 0, "stops": [{"colour": "#000000", "at": 0}, {"colour": "#FFFFFF", "at": 100}]}
    assert one(band(fill_gradient=gradient))["fill_gradient"]["stops"][1]["colour"] == "#FFFFFF"
    assert one(shape(fill_gradient=gradient))["fill_gradient"]["type"] == "linear"


def test_an_image_layer_takes_the_photo_filter_with_its_two_colours():
    out = one(image(filter="duotone", duotone_dark="#102030"))
    assert out["filter"] == "duotone" and out["duotone_dark"] == "#102030" and out["duotone_light"] == "#DFFF8F"


def test_a_span_takes_text_case_and_uppercase_stays():
    out = one(text(spans=[{"text": "a", "text_case": "lower", "uppercase": True}, {"text": "b"}]))
    assert out["spans"][0]["text_case"] == "lower" and out["spans"][0]["uppercase"] is True and "text_case" not in out["spans"][1]
    refused([text(spans=[{"text": "a", "text_case": "shout"}])])


def test_a_background_image_takes_adjust():
    asset = uid()
    out = normalize_document(document([], background={"kind": "image", "asset_id": asset, "adjust": ADJUST}),
                             asset_colours={asset: "#808080"}, check_contrast=False)
    assert out["front"]["background"]["adjust"] == ADJUST
    plain = normalize_document(document([], background={"kind": "image", "asset_id": asset}),
                               asset_colours={asset: "#808080"}, check_contrast=False)
    assert "adjust" not in plain["front"]["background"]


def test_a_side_takes_a_pattern_on_both_sides():
    out = normalize_document(document([]) | {"front": {"layers": [], "pattern": PATTERN},
                                             "back": {"layers": [], "pattern": {**PATTERN, "kind": "hex"}}},
                             check_contrast=False)
    assert out["front"]["pattern"] == {"kind": "dots", "colour": "#006E63", "scale_mm": 4.0}
    assert out["back"]["pattern"]["kind"] == "hex"


# --- refused elsewhere ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("row,extra", [
    (image, {"text_case": "upper"}), (shape, {"text_case": "upper"}), (logo, {"text_case": "upper"}),
    (shape, {"curve_deg": 10}), (image, {"curve_deg": 10}), (band, {"curve_deg": 10}),
    (image, {"hollow": True}), (shape, {"hollow": True}),
    (text, {"adjust": ADJUST}), (shape, {"adjust": ADJUST}), (logo, {"adjust": ADJUST}), (band, {"adjust": ADJUST}),
    (text, {"alt": "x"}), (shape, {"alt": "x"}), (band, {"alt": "x"}), (qr, {"alt": "x"}),
    (logo, {"filter": "grey"}), (shape, {"filter": "grey"}), (text, {"duotone_dark": "#000000"}),
    (text, {"arrow": "end"}), (band, {"arrow": "end"}), (image, {"dash": "dashed"}), (shape, {"arrow": "end"}),
    (shape, {"dash": "dotted"}),
    (text, {"pattern": PATTERN}), (photo, {"pattern": PATTERN}), (logo, {"pattern": PATTERN}), (image, {"pattern": PATTERN}),
    (line, {"pattern": PATTERN}),
    (text, {"flip_x": True}), (qr, {"flip_x": True}), (text, {"flip_y": True}),
    (text, {"fill_gradient": {"type": "linear", "angle_deg": 0, "stops": [{"colour": "#000000", "at": 0}, {"colour": "#FFFFFF", "at": 100}]}}),
])
@pytest.mark.parametrize("face", FACES)
def test_a_new_key_is_refused_on_other_kinds(row, extra, face):
    with pytest.raises(ValidationError):
        one(row(**extra), face)


def test_an_unknown_key_is_still_refused():
    refused([text(text_cases="upper")])
    refused([shape(sparkle=True)])
    with pytest.raises(ValidationError):
        normalize_document(document([]) | {"front": {"layers": [], "texture": {}}}, check_contrast=False)


# --- bounds -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("row", [
    text(text_case="shout"), text(text_case=1), text(curve_deg=271), text(curve_deg=-271), text(curve_deg="90"),
    text(curve_deg=float("nan")), text(hollow="yes"), text(hollow=1),
    image(adjust={"brightness_pct": 201}), image(adjust={"contrast_pct": -1}), image(adjust={"saturation_pct": 250}),
    image(adjust={"blur_mm": 4.5}), image(adjust={"hue": 10}), image(adjust="bright"), image(adjust=[]),
    image(alt="x" * 121), image(alt=5), image(alt="two\nlines"),
    image(filter="sepia"), line(arrow="up"), line(dash="wavy"), line(arrow=1),
    shape(pattern={"kind": "dots", "colour": "#006E63"}), shape(pattern={"kind": "dots", "scale_mm": 4}),
    shape(pattern={**PATTERN, "kind": "stars"}), shape(pattern={**PATTERN, "colour": "red"}),
    shape(pattern={**PATTERN, "scale_mm": 1.4}), shape(pattern={**PATTERN, "scale_mm": 20.5}),
    shape(pattern={**PATTERN, "thickness_pct": 4}), shape(pattern={**PATTERN, "thickness_pct": 51}),
    shape(pattern={**PATTERN, "angle_deg": 181}), shape(pattern={**PATTERN, "opacity_pct": 4}),
    shape(pattern={**PATTERN, "opacity_pct": 101}), shape(pattern={**PATTERN, "extra": 1}), shape(pattern="dots"),
    logo(flip_x="yes"), band(flip_y=1),
], ids=lambda row: "-".join(sorted(set(row) - {"id", "kind", "name", "x_mm", "y_mm", "w_mm", "h_mm"})))
@pytest.mark.parametrize("face", FACES)
def test_a_bound_violation_is_refused(row, face):
    refused([row], face)


def test_the_bounds_edges_are_accepted():
    assert one(text(curve_deg=270))["curve_deg"] == 270 and one(text(curve_deg=-270))["curve_deg"] == -270
    out = one(image(adjust={"brightness_pct": 0, "contrast_pct": 200, "saturation_pct": 200, "blur_mm": 4}))
    assert out["adjust"] == {"brightness_pct": 0, "contrast_pct": 200, "saturation_pct": 200, "blur_mm": 4}
    assert len(one(image(alt="x" * 120))["alt"]) == 120
    assert one(shape(pattern={**PATTERN, "scale_mm": 1.5, "thickness_pct": 50, "opacity_pct": 5}))["pattern"]["scale_mm"] == 1.5


def test_curved_text_is_latin_only():
    assert one(text(text="Anne-Marie O'Brien", curve_deg=60))["curve_deg"] == 60
    refused([text(text="മലയാളം", curve_deg=60)])
    refused([text(spans=[{"text": "ഹിന്दी"}], curve_deg=-60)])
    assert one(text(text="മലയാളം"))["text"] == "മലയാളം"  # straight non-Latin text is untouched


# --- sparse -----------------------------------------------------------------------------------------------------

def test_the_back_side_normalises_like_the_front_for_the_whole_kitchen_sink():
    front, back = clean(KITCHEN_SINK)["front"]["layers"], clean(KITCHEN_SINK, "back")["back"]["layers"]
    assert [{k: v for k, v in row.items() if k != "id"} for row in front] == [{k: v for k, v in row.items() if k != "id"} for row in back]


def test_a_back_side_takes_a_pattern_and_a_background_adjust_and_budgets_it():
    asset = uid()
    out = normalize_document(document([]) | {"back_enabled": True, "back": {
        "layers": [], "pattern": {**PATTERN, "kind": "waves"},
        "background": {"kind": "image", "asset_id": asset, "adjust": ADJUST}}}, asset_colours={asset: "#808080"}, check_contrast=False)
    assert out["back"]["pattern"]["kind"] == "waves" and out["back"]["background"]["adjust"] == ADJUST
    big = {"stock": "custom", "page_width_mm": 200, "page_height_mm": 200}
    with pytest.raises(ValidationError, match="too fine"):
        normalize_document(document([], **big) | {"back": {"layers": [], "pattern": {**PATTERN, "scale_mm": 2}}}, check_contrast=False)
    with pytest.raises(ValidationError):
        normalize_document(document([]) | {"back": {"layers": [], "pattern": {**PATTERN, "kind": "stars"}}}, check_contrast=False)


def test_a_default_is_omitted():
    out = one(text(text_case=None, curve_deg=0, hollow=False))
    assert not {"text_case", "curve_deg", "hollow"} & set(out)
    out = one(image(adjust={"brightness_pct": 100, "contrast_pct": 100, "saturation_pct": 100, "blur_mm": 0}, filter="none",
                    alt="  ", flip_x=False))
    assert not {"adjust", "filter", "duotone_dark", "alt", "flip_x"} & set(out)
    assert one(image(adjust={"brightness_pct": 150, "contrast_pct": 100}))["adjust"] == {"brightness_pct": 150}
    assert "adjust" not in one(photo(adjust={}))
    out = one(logo(flip_x=False, flip_y=False))
    assert "flip_x" not in out and "flip_y" not in out
    assert not {"arrow", "dash", "pattern"} & set(one(line(arrow=None, dash=None)))
    assert one(shape(pattern=None)).get("pattern") is None and "pattern" not in one(shape(pattern=None))


def test_a_pattern_keeps_only_its_non_defaults():
    row = one(shape(pattern={**PATTERN, "thickness_pct": 20, "angle_deg": 30, "opacity_pct": 100}))["pattern"]
    assert row == {"kind": "dots", "colour": "#006E63", "scale_mm": 4.0}  # angle is dropped for dots
    row = one(shape(pattern={**PATTERN, "kind": "crosshatch", "angle_deg": 30, "thickness_pct": 35, "opacity_pct": 60}))["pattern"]
    assert row == {"kind": "crosshatch", "colour": "#006E63", "scale_mm": 4.0, "angle_deg": 30.0, "thickness_pct": 35.0,
                   "opacity_pct": 60.0}


def test_a_photo_keeps_its_always_present_filter_keys_and_an_image_does_not():
    out = one(photo())
    assert out["filter"] == "none" and out["duotone_dark"] == "#142C2A"
    out = one(image())
    assert "filter" not in out and "duotone_dark" not in out and "adjust" not in out


def test_text_case_and_the_legacy_uppercase_flag_coexist():
    out = one(text(uppercase=True, text_case="lower"))
    assert out["uppercase"] is True and out["text_case"] == "lower"
    assert layout_canva.effective_case(out) == "lower"
    assert layout_canva.effective_case(one(text(uppercase=True))) == "upper"
    assert layout_canva.effective_case(one(text())) is None
    assert "text_case" not in one(text(uppercase=True))


def test_a_normalised_document_normalises_again_unchanged():
    first = clean(KITCHEN_SINK)
    assert normalize_document(first, check_contrast=False) == first


def test_the_kitchen_sink_renders_through_the_lane_stubs():
    doc = normalize_document(document(KITCHEN_SINK) | {"front": {"layers": KITCHEN_SINK, "pattern": PATTERN},
                                                       "back": {"layers": []}}, check_contrast=False)
    assets = {row["asset_id"]: png() for row in doc["front"]["layers"] if row["kind"] == "image"}
    pdf = render_pdf(doc, RenderContext(values={"name": "Fathima Shenza"}, assets=assets))
    assert pdf.startswith(b"%PDF")


# --- pattern budget ---------------------------------------------------------------------------------------------

def test_a_pattern_too_fine_for_its_area_is_refused():
    big = {"stock": "custom", "page_width_mm": 200, "page_height_mm": 200}
    fine = {"front": {"layers": [], "pattern": {**PATTERN, "scale_mm": 2}}, "back": {"layers": []}}
    with pytest.raises(ValidationError, match="too fine"):
        normalize_document(document([], **big) | fine, check_contrast=False)
    ok = {"front": {"layers": [], "pattern": {**PATTERN, "scale_mm": 5}}, "back": {"layers": []}}
    assert normalize_document(document([], **big) | ok, check_contrast=False)["front"]["pattern"]["scale_mm"] == 5
    # the boundary is area / scale^2 <= 6000: 200 x 200 mm at 2.58 mm is 6009 (refused), at 2.6 mm is 5917 (accepted)
    edge = lambda scale: normalize_document(document([], **big) | {"front": {"layers": [], "pattern": {**PATTERN, "scale_mm": scale}},
                                                                    "back": {"layers": []}}, check_contrast=False)
    assert edge(2.6)["front"]["pattern"]["scale_mm"] == 2.6
    with pytest.raises(ValidationError):
        edge(2.58)


def test_a_layer_pattern_is_budgeted_by_the_layers_own_area():
    assert one(layer("shape", 0, 0, 53, 80, shape="rect", fill="#E7F3F1", pattern={**PATTERN, "scale_mm": 1.5}))["pattern"]
    with pytest.raises(ValidationError, match="too fine"):
        one(layer("shape", 0, 0, 300, 300, shape="rect", fill="#E7F3F1", pattern={**PATTERN, "scale_mm": 1.5}),
            stock="custom", page_width_mm=300, page_height_mm=300)


# --- the frozen legacy documents --------------------------------------------------------------------------------

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def test_the_legacy_fixture_includes_two_sided_documents_with_real_backs():
    two_sided = [case for case in LEGACY if case["expected"]["back_enabled"] and case["expected"]["back"]["layers"]]
    assert len(two_sided) >= 10 and all(case["expected"]["back"]["layers"] for case in two_sided)


def test_the_legacy_fixture_covers_the_studio_inputs_every_built_in_look_and_the_certificates():
    ids = {case["id"] for case in LEGACY}
    assert sum(item.startswith("studio-compat/") for item in ids) == 8
    assert sum(item.startswith("builtin/") for item in ids) >= 28 and sum(item.startswith("certificate/") for item in ids) == 6
    assert any(item.endswith("/dark") for item in ids) and any(item.endswith("/light") for item in ids)


@pytest.mark.parametrize("case", LEGACY, ids=lambda case: case["id"])
def test_a_stored_document_normalises_exactly_as_before_the_canva_keys(case):
    now = normalize_document(case["input"], check_contrast=False)
    assert _canonical(now) == _canonical(case["expected"])
    assert normalize_document(case["expected"], check_contrast=False) == case["expected"]  # and stays put on re-save
    assert not any(key in layer_row for side in ("front", "back") for layer_row in now[side]["layers"]
                   for key in ("text_case", "curve_deg", "hollow", "adjust", "alt", "arrow", "dash", "pattern"))
    assert "pattern" not in now["front"] and "pattern" not in now["back"]


# --- the colour-path registry -----------------------------------------------------------------------------------

COLOUR_CALLS = {"hexc", "_hex", "_colour", "hex_colour"}
VALIDATORS = ("layout.py", "layout_layers.py", "layout_studio.py", "layout_certificate.py", "layout_canva.py", "studio_icons.py")


def _key_of(node):
    """The document key a colour validator call reads: `value["fill"]` or `value.get("fill", default)`."""
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
        return node.slice.value
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
            and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
        return node.args[0].value
    return None


def _validated_colour_keys():
    keys, unresolved = set(), []
    for name in VALIDATORS:
        for node in ast.walk(ast.parse((APP / name).read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            callee = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if callee in COLOUR_CALLS:
                key = _key_of(node.args[0])
                (keys.add(key) if key else unresolved.append(f"{name}:{node.lineno}"))
    return keys, unresolved


def test_the_colour_paths_cover_every_key_a_validator_reads_as_a_colour():
    keys, unresolved = _validated_colour_keys()
    # A validator call whose first argument is not a literal `value["k"]` / `value.get("k")` cannot be matched to a path.
    # Rewrite it that way, or extend `_key_of`, so the colour registry (and replace-everywhere) cannot miss the key.
    assert not unresolved, unresolved
    leaves = {path.rsplit(".", 1)[-1] for path in layout_canva.COLOUR_PATHS}
    assert keys == leaves, f"validators read {sorted(keys - leaves)} unregistered; registry lists {sorted(leaves - keys)} unread"


def test_every_colour_path_names_both_sides_and_the_watermark():
    paths = layout_canva.COLOUR_PATHS
    assert "watermark.colour" in paths and len(paths) == len(set(paths))
    side = [path.split(".", 1)[1] for path in paths if path.startswith("front.")]
    assert side == [path.split(".", 1)[1] for path in paths if path.startswith("back.")]
    assert {"front.pattern.colour", "front.layers[].pattern.colour", "front.layers[].fill_gradient.stops[].colour",
            "front.layers[].spans[].colour", "front.layers[].duotone_dark"} <= set(paths)
    assert set(layout_canva.COLOUR_PATH_KINDS) <= set(paths)


def test_colour_paths_fixture_matches_the_code():
    spec = importlib.util.spec_from_file_location(
        "l0_foundation", Path(__file__).resolve().parents[4] / "scripts" / "export_canva_fixtures" / "l0_foundation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = json.dumps(module.render_colour_paths(), indent=1, sort_keys=True) + "\n"
    assert (FIXTURES / "colour_paths.json").read_text(encoding="utf-8") == expected, \
        "run: python scripts/export_canva_fixtures l0"


# --- the fixed lane hooks ---------------------------------------------------------------------------------------

STUBS = {
    "apps.card_designs.rendering_curved": ("draw_curved", ["canvas", "text", "layer", "colour", "x", "top", "box_width", "box_height"]),
    "apps.card_designs.rendering_adjust": ("adjust_image", ["image", "adjust", "dpi"]),
    "apps.card_designs.rendering_pattern": ("draw_pattern", ["canvas", "pattern", "x", "y", "w", "h", "mono"]),
    "apps.card_designs.rendering_lines": ("draw_line", ["canvas", "document", "side", "index", "layer", "context", "box"]),
    "apps.card_designs.text_case": ("apply_case", ["text", "mode"]),
}


@pytest.mark.parametrize("module,spec", STUBS.items())
def test_the_lane_stub_keeps_its_signature(module, spec):
    name, parameters = spec
    assert list(inspect.signature(getattr(importlib.import_module(module), name)).parameters) == parameters


def test_the_side_pattern_hook_keeps_its_signature():
    from apps.card_designs import rendering_pattern
    assert list(inspect.signature(rendering_pattern.draw_side_pattern).parameters) == ["canvas", "document", "side", "context"]


def test_a_dashed_line_still_prints_today_as_the_plain_line_and_a_curve_prints_straight():
    plain = render_pdf(normalize_document(document([line()]), check_contrast=False), RenderContext())
    arrowed = render_pdf(normalize_document(document([line(arrow="end", dash="dashed")]), check_contrast=False), RenderContext())
    assert plain.startswith(b"%PDF") and arrowed.startswith(b"%PDF")
    curved = render_pdf(normalize_document(document([text(curve_deg=45, text_case="upper")]), check_contrast=False), RenderContext())
    assert curved.startswith(b"%PDF")


def test_the_studio_url_hook_collects_the_lane_route_files():
    from apps.card_designs import urls_admin, urls_studio, urls_studio_brand, urls_studio_preview
    assert urls_studio.urlpatterns == [*urls_studio_preview.urlpatterns, *urls_studio_brand.urlpatterns]
    assert all(pattern in urls_admin.urlpatterns for pattern in urls_studio.urlpatterns)
    assert "urls_studio.urlpatterns" in (APP / "urls_admin.py").read_text(encoding="utf-8")
