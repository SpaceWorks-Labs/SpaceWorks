"""L0 (foundation): `colour_paths.json` (regenerated) and `canva_legacy_docs.json` (FROZEN, written once).

`canva_legacy_docs.json` holds stored documents (the studio compat inputs plus every built-in look, both themes) and the
output the validator produced for each BEFORE the Canva additions. A test asserts today's validator still produces exactly
that, so no existing design can change. Like `legacy_defaults.json` it is never regenerated: `freeze_legacy_documents`
refuses to overwrite an existing file.
"""
import json
from pathlib import Path

LEGACY = "canva_legacy_docs.json"
COLOURS = "colour_paths.json"


def _dump(data):
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def legacy_inputs():
    from apps.card_designs.default_templates import LABELS, THEMES, build
    from apps.card_designs.default_templates.certificates import CERTIFICATE_LOOKS
    from apps.card_designs.default_templates import build_certificate
    root = Path(__file__).resolve().parents[2] / "backend" / "apps" / "card_designs" / "fixtures"
    rows = [(f"studio-compat/{case['id']}", case["input"])
            for case in json.loads((root / "studio_compat_cases.json").read_text(encoding="utf-8"))["cases"]]
    for theme in THEMES:
        rows += [(f"builtin/{key}/{theme}", build(key, "member_cards", theme)) for key in LABELS]
        rows += [(f"certificate/{key}/{theme}", build_certificate(key, theme)) for key in CERTIFICATE_LOOKS]
    return rows


def freeze_legacy_documents(out_dir):
    """Write the frozen fixture from the CURRENT validator. Only valid before any Canva key exists in the validator."""
    from apps.card_designs.layout import normalize_document
    path = Path(out_dir) / LEGACY
    if path.exists():
        raise SystemExit(f"{LEGACY} is frozen; refusing to overwrite it")
    cases = [{"id": name, "input": document, "expected": normalize_document(document, check_contrast=False)}
             for name, document in legacy_inputs()]
    path.write_text(_dump({"description": "Stored documents and their normalised form from before the Canva schema "
                                          "additions (frozen; never regenerate).", "cases": cases}), encoding="utf-8", newline="\n")
    return [LEGACY]


def render_colour_paths():
    from apps.card_designs import layout_canva
    return {"description": "Every colour-bearing dotted path of a v3 document (list = []). Generated from "
                           "apps.card_designs.layout_canva.COLOUR_PATHS.",
            "paths": list(layout_canva.COLOUR_PATHS), "layer_kinds": {key: list(value) for key, value
                                                                      in layout_canva.COLOUR_PATH_KINDS.items()}}


def write(out_dir):
    path = Path(out_dir) / COLOURS
    path.write_text(_dump(render_colour_paths()), encoding="utf-8", newline="\n")
    return [COLOURS]
