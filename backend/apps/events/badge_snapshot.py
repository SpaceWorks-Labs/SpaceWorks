"""The badge projection shared by the event card holder and the offline roster (parity E-B2).

One function decides what a badge may carry, so a printed card, a desk print and the encrypted offline roster can
never disagree. Privacy rules (SPEC §4.4, decision 294):

* the email is included only when the resolved design actually prints it;
* a registration answer (`field:<key>`) is included only when the design prints that exact key AND the question
  is not marked sensitive in the registration form; a version 2 question must also be marked printable, and its
  answer must be one the staff list shows (`answer_disclosure.listed_answers`): closed to organisers, never printed;
* the roster carries the same, nothing more, plus a reference to a consented photo (never the bytes).
"""
import json

from django.utils.translation import gettext
from apps.card_designs.constants import CARD_ANSWER_FIELD_PREFIX
from apps.events.constants import BADGE_FIELD_VALUE_MAX_LENGTH
from apps.forms_schema.questions import badge_questions, form_questions, is_versioned


def printed_tags(document):
    """Every data tag a design prints, whether placed as a data field layer or inside a text layer."""
    from apps.card_designs.data_fields import tags_in
    from apps.card_designs.layout import sides
    tags = set()
    for side in sides(document):
        for layer in document[side]["layers"]:
            if layer.get("field"):
                tags.add(layer["field"])
            tags.update(tags_in(layer.get("text") or ""))
    return tags


def allowed_keys(event):
    """-> (set of printable question keys, True when a form exists). Sensitive and file questions are excluded."""
    from apps.card_designs.render_memo import memoized
    return memoized("badge_registration_form", event.pk, lambda: _load_allowed_keys(event))


def _load_allowed_keys(event):
    from .models import EventFormRevision
    schema = event.custom_form
    if schema is None:
        row = EventFormRevision.objects.filter(event=event, form_key="registration").order_by("-revision").first()
        schema = row.schema if row else None
    if not form_questions(schema) and not is_versioned(schema):
        return set(), False
    keys = set()
    for item in badge_questions(schema):
        if not item.get("sensitive") and item.get("type") != "file":
            key = item.get("key") or item.get("id")
            if key:
                keys.add(str(key))
    return keys, True


def _is_snapshot(raw):
    """What a validated form stores in either version: `{"version", "answers": [{"id", "value", ...}]}`."""
    return isinstance(raw, dict) and raw.get("version") in (1, 2) and isinstance(raw.get("answers"), list)


def _answers(event, registration, forms):
    from .answer_disclosure import listed_answers
    raw = listed_answers(event, registration.custom_answers, forms)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if not isinstance(raw, dict):
        return {}
    if _is_snapshot(raw):
        return {
            # A version 2 choice stores option ids; its readable labels were saved beside them.
            str(row.get("id")): row.get("display_labels", row.get("value")) for row in raw["answers"]
            if isinstance(row, dict) and not row.get("sensitive") and not row.get("withheld")
        }
    return {str(key): value for key, value in raw.items()}


def _text(value):
    if isinstance(value, bool):
        return gettext("Yes") if value else gettext("No")
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(item) for item in value if isinstance(item, (str, int, float)))
    if not isinstance(value, (str, int, float)):
        return ""
    return str(value).strip()[:BADGE_FIELD_VALUE_MAX_LENGTH]


def answer_values(event, registration, tags, form=None, forms=None):
    """`field:<key>` -> printed text, only for keys the design prints and the form allows.

    `form` is `allowed_keys(event)` computed once by a caller that projects many registrations, and
    `forms` one empty dict for all of them, which keeps the event's earlier forms (`answer_disclosure`)."""
    wanted = {tag[len(CARD_ANSWER_FIELD_PREFIX):] for tag in tags if tag.startswith(CARD_ANSWER_FIELD_PREFIX)}
    if not wanted:
        return {}
    allowed, has_form = form if form is not None else allowed_keys(event)
    if has_form and not wanted & allowed:
        return {}  # nothing may be printed, so the answers and the form's history are not read
    if not has_form and _is_snapshot(registration.custom_answers or {}):
        return {}  # the form is gone, so nothing shows which answers may be printed
    if forms is None:
        from apps.card_designs.render_memo import memoized
        forms = memoized("badge_answer_forms", event.pk, dict)
    answers = _answers(event, registration, forms)
    result = {}
    for key in wanted:
        if has_form and key not in allowed:
            continue
        text = _text(answers.get(key))
        if text:
            result[CARD_ANSWER_FIELD_PREFIX + key] = text
    return result


def crew_text(event, registration):
    """The crew chip ("Volunteer · Door", "Mentor", "Crew") or "" for a non-crew registration."""
    from .contributions.crew_reads import crew_labels
    return crew_labels(event, [registration.pk]).get(registration.pk, "")


def projection(event, registration, tags, *, crew=None, form=None, forms=None):
    """The registration-derived badge values: crew text, email (if printed) and printed answers.

    `crew` (the crew chip text), `form` and `forms` are optional precomputed values for bulk callers (the roster)."""
    values = {"crew_kind": crew_text(event, registration) if crew is None else crew}
    if "email" in tags:
        values["email"] = registration.email or ""
    values.update(answer_values(event, registration, tags, form, forms))
    from .badge_live_fields import live_values  # EVENT-DESIGNS: date, time, venue, ticket type, seat, zone (only if printed)
    values.update(live_values(event, registration, tags))
    return values


def sponsor_logos(event, limit=6):
    """Active sponsors' logos in order (public image bucket), as PNG bytes keyed sponsor_1..sponsor_N."""
    from apps.card_designs.render_memo import memoized
    return memoized("badge_sponsor_logos", (event.pk, limit), lambda: _load_sponsor_logos(event, limit))


def _load_sponsor_logos(event, limit):
    from apps.card_designs.images import read_public_image
    from .contributions.models_roles import EventSponsor
    rows = EventSponsor.objects.filter(event=event, active=True).exclude(logo_reference="").order_by("pk")
    logos = {}
    for row in rows[:limit]:
        data = read_public_image(row.logo_reference)
        if data:
            logos[f"sponsor_{len(logos) + 1}"] = data
    return logos
