"""Text case (`text_case`: upper | lower | title) for the shared engine.

`apply_case(text, mode)` returns `text` re-cased; `mode` is None (as typed) or one of `layout_canva.TEXT_CASES`. It runs
AFTER data-tag substitution and translation and BEFORE fitting and wrapping (`rendering_layers._text` for plain text,
`rendering_rich.resolve` per span). The TypeScript twin is `frontend/.../card-designer/textCase.ts`; both are held to the
same golden strings (`fixtures/text_case.json`).

Title case capitalises the first letter of every word and lowers the rest. A word starts after whitespace, a hyphen, a
dash, a slash, a bracket and so on (Anne-Marie), and after an apostrophe only when ONE letter precedes it (O'Brien,
D'Angelo, but "don't" stays "Don't"). Digits belong to the word (3rd). Combining marks stay with their letter.
"""
import unicodedata

APOSTROPHES = ("'", "’", "ʼ")


def _title(text):
    out, start, run = [], True, 0
    for char in text:
        group = unicodedata.category(char)[0]
        if group == "L":
            out.append(char.upper() if start else char.lower())
            start, run = False, run + 1
        elif group in ("M", "N"):
            out.append(char)
            start = False
            if group == "N":
                run += 1
        elif char in APOSTROPHES:
            out.append(char)
            start = run == 1  # O'Brien, D'Angelo; not don't or rock'n'roll
            run = 0 if start else run
        else:
            out.append(char)
            start, run = True, 0
    return "".join(out)


def apply_case(text, mode):
    """`text` re-cased for `mode` (None / unknown mode: as typed)."""
    if mode == "upper":
        return text.upper()
    if mode == "lower":
        return text.lower()
    if mode == "title":
        return _title(text)
    return text


def span_case(span, layer):
    """The case a rich-text span is set in: its own `text_case`, else its own legacy `uppercase` (False = as typed),
    else the layer's (`text_case` wins over the layer's `uppercase`)."""
    if span.get("text_case"):
        return span["text_case"]
    own = span.get("uppercase")
    if own is not None:
        return "upper" if own else None
    return layer.get("text_case") or ("upper" if layer.get("uppercase") else None)
