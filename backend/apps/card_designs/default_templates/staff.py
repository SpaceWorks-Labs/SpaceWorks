"""Staff ID card templates (O-B4 part 2): every member look, re-labelled for staff, plus a STAFF band.

A staff card reuses the shipped member/programme layouts, so the designer, previews, light and dark themes
and stock presets all work unchanged. This post-processor only swaps what is member-specific:

* `{{programme}}`/`{{event}}` eyebrow text becomes "Staff"; plan and programme fields show the held roles;
  member-since shows the machine scope; any desk QR becomes the public check QR (a staff card has no desk QR);
* a small teal STAFF pill sits inside the safe area, in the free spot nearest the bottom-right corner (a full-width edge
  band was retired with the Canva looks); cream on teal passes the 4.5:1 contrast check in both themes.
"""
from .builders import CREAM, TEAL, Builder

PILL_W, PILL_H, INSET, STEP = 22.0, 4.0, 3.0, 0.5
DECORATION = ("band", "shape", "perforation")  # what the pill may sit over; every other layer is an obstacle
FIELD_SWAPS = {"plan": "roles", "programme": "roles", "event": "roles", "member_since": "machine_scope",
               "valid_until": "valid_until", "role": "roles"}
LABEL_SWAPS = {"Plan": "Roles", "Programme": "Roles", "Event": "Roles", "Member since": "Scope"}


def _relabel(layer):
    layer = dict(layer)
    if layer["kind"] == "desk_qr":
        layer["kind"] = "verify_qr"
    elif layer["kind"] == "data_field":
        layer["field"] = FIELD_SWAPS.get(layer["field"], layer["field"])
    elif layer["kind"] == "text":
        text = layer.get("text") or ""
        if "{{programme}}" in text or "{{event}}" in text:
            layer["text"] = "Staff"
        elif text in LABEL_SWAPS:
            layer["text"] = LABEL_SWAPS[text]
        elif text in ("Show at the desk", "Show at the door"):
            layer["text"] = "Scan to check"
    return layer


def _free_slot(layers, width, height):
    """Top-left of the first PILL_W x PILL_H spot inside the safe area that no content layer touches, searched from the
    bottom-right corner leftwards, then upwards. Falls back to the corner itself when the card is full."""
    blocks = [(layer["x_mm"] - 0.5, layer["y_mm"] - 0.5, layer["x_mm"] + layer["w_mm"] + 0.5, layer["y_mm"] + layer["h_mm"] + 0.5)
              for layer in layers if layer["kind"] not in DECORATION]
    y = height - INSET - PILL_H
    while y >= INSET:
        x = width - INSET - PILL_W
        while x >= INSET:
            if not any(x < bx2 and x + PILL_W > bx1 and y < by2 and y + PILL_H > by1 for bx1, by1, bx2, by2 in blocks):
                return x, y
            x -= STEP
        y -= STEP
    return width - INSET - PILL_W, height - INSET - PILL_H


def _band(side):
    x, y = _free_slot(side["layers"], side["page_width_mm"], side["page_height_mm"])
    builder = (Builder("staff-band").band("Staff pill", x, y, PILL_W, PILL_H, TEAL, PILL_H / 2)
               .text("Staff pill text", "Staff", x, y + 0.7, PILL_W, 2.6, size=6, weight=700, colour=CREAM,
                     align="center", upper=True, tracking=1.2))
    return builder.layers


def staff_document(document, theme="light"):
    """-> the staff version of a member/programme template document (see the module docstring)."""
    front = {**document["front"], "layers": [_relabel(layer) for layer in document["front"]["layers"]]}
    front["layers"] = front["layers"] + _band(front)
    back = {**document["back"], "layers": [_relabel(layer) for layer in document["back"]["layers"]]}
    return {**document, "front": front, "back": back}
