"""Static items of a form-v2 schema: section headings (parity O-B2).

A heading carries no answer, so it is NOT a question: it lives in an optional top-level `sections` list and is
anchored to the question it appears above. Every consumer that walks `questions` (answer validation, conditions,
snapshots, exports, the Events forms) therefore keeps working unchanged and never sees a heading; only a renderer
that wants headings asks for `schema_items`. A schema without `sections` is exactly what it was before.

    "sections": [{"id": "about", "before": "<question id>", "heading": "About you", "help": "optional text"}]

A heading is shown when at least one question below it (up to the next heading) is visible; that rule lives in
the renderer because visibility needs the live answers.
"""
import re

MAX_SECTIONS = 20
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_KEYS = {"id", "before", "heading", "help", "kind", "body", "image_url", "alt", "page_break"}
BLOCK_KINDS = ("heading", "description", "image")


def _fail(message):
    from .schema_v2 import fail
    fail(message)


def validate_sections(raw, question_ids):
    """Normalised copy of `raw`; every heading must sit above a real question and ids must be unique."""
    if not isinstance(raw, list) or len(raw) > MAX_SECTIONS:
        _fail(f"Use at most {MAX_SECTIONS} section headings.")
    seen, result = set(), []
    for item in raw:
        if not isinstance(item, dict) or set(item) - _KEYS or not {"id", "before"} <= set(item):
            _fail("A section needs an id and the question it sits above.")
        kind = item.get("kind", "heading")
        if kind not in BLOCK_KINDS or (kind == "heading" and "heading" not in item):
            _fail("A section is a heading, a description or an image.")
        sid = item["id"]
        if not isinstance(sid, str) or not _ID.fullmatch(sid) or sid in seen or sid in question_ids:
            _fail("Use unique stable section IDs.")
        if not isinstance(item["before"], str) or item["before"] not in question_ids:
            _fail("A section must sit above an existing question.")
        seen.add(sid)
        entry = {"id": sid, "before": item["before"]}
        if kind != "heading":
            entry["kind"] = kind
        if "heading" in item:
            entry["heading"] = _text(item["heading"], 120, blank=kind != "heading")
        if "help" in item:
            entry["help"] = _text(item["help"], 1000, blank=True)
        if kind == "description":
            entry["body"] = _text(item.get("body"), 5000, blank=False)
        elif "body" in item:
            _fail("Only a description block has a body.")
        if kind == "image":
            entry["image_url"] = _image_url(item.get("image_url"))
            entry["alt"] = _text(item.get("alt"), 200, blank=False)
        elif "image_url" in item or "alt" in item:
            _fail("Only an image block has an image.")
        if "page_break" in item:
            if type(item["page_break"]) is not bool or kind != "heading":
                _fail("Only a heading can start a new page.")
            entry["page_break"] = item["page_break"]
        result.append(entry)
    return result


def _image_url(value):
    """An image block shows a public https image; no scheme tricks, no credentials, no data: URIs."""
    from urllib.parse import urlsplit
    if not isinstance(value, str) or not 8 <= len(value) <= 2048:
        _fail("Use an https image link.")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        _fail("Use an https image link.")
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None
            or "\\" in value or port == 0 or any(c.isspace() for c in value)):
        _fail("Use an https image link.")
    return value


def _text(value, maximum, *, blank):
    if not isinstance(value, str) or len(value.strip()) > maximum or (not blank and not value.strip()):
        _fail(f"Use {'0' if blank else '1'}-{maximum} characters.")
    return value.strip()


def schema_items(schema):
    """Questions and static blocks in render order: [{"kind": "section"|"question", ...}].

    A section item carries `block`: "heading" | "description" | "image"."""
    if not isinstance(schema, dict):
        return []
    sections = {}
    for section in schema.get("sections") or []:
        sections.setdefault(section["before"], []).append(section)
    items = []
    for question in schema.get("questions", []):
        items.extend({**section, "kind": "section", "block": section.get("kind", "heading")} for section in sections.get(question["id"], []))
        items.append({"kind": "question", **question})
    return items


def reanchor_sections(schema, kept_questions):
    """Headings for a filtered question list: one above a removed question moves to the next kept one.

    A heading with no kept question below it is dropped (nothing to introduce).
    """
    kept = {question["id"] for question in kept_questions}
    order = [question["id"] for question in schema.get("questions", [])]
    result = []
    for section in schema.get("sections") or []:
        start = order.index(section["before"]) if section["before"] in order else len(order)
        target = next((qid for qid in order[start:] if qid in kept), None)
        if target is not None:
            result.append({**section, "before": target})
    return result
