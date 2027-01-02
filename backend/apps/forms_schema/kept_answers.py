"""Stored answers that a staff edit did not show stay stored (decision 2479).

A form changes after people answered it: a question or an option is removed, a question takes another type, a condition
starts to hide it. An edit sends answers to the questions of today, so the older answer is neither confirmed nor
cleared by it. It keeps its words, its label and who may read it; only retention, the deletion of the person's data and
the person themself remove it.
"""
from dataclasses import dataclass, field

from .answer_listing import snapshot_rows, versioned
from .answers_v2 import normalize_answer
from .conditions import visible
from .legacy import _canonical_answer
from .profile_fields import ProfileValueError, normalize_profile_value
from .questions import form_questions, is_versioned
from .stored_answers import carried_answers


@dataclass(frozen=True)
class KeptAnswers:
    #: {question id: the value conditions look at}: these questions are not validated, their rows stay as stored.
    held: dict = field(default_factory=dict, repr=False)
    rows: tuple = field(default=(), repr=False)


def _fits(schema, question, row, value):
    """Whether the stored answer, whole, is still an answer to the question of today."""
    age = question["type"] == "age_at_event"
    if "value" not in row:
        return age and row.get("type") == "age_at_event"  # an age keeps its own way (`answer_merge.kept_ages`)
    if age or value is None:
        return False
    if isinstance(row["value"], list) and isinstance(value, dict) and len(value.get("option_ids", ())) < len(row["value"]):
        return False  # one of several options is gone
    try:
        if not is_versioned(schema):
            _canonical_answer(question, value)
            return True
        value = normalize_answer(question, value)
        if question.get("profile_field_key") and isinstance(value, dict) and question["type"] in ("single_choice", "multi_choice"):
            value = value.get("option_id", value.get("option_ids"))
        if question.get("profile_field_key"):
            normalize_profile_value(question["profile_field_key"], value)
    except (ProfileValueError, ValueError):
        return False
    return True


def _hidden_today(schema, values):
    """Questions the stored answers alone do not show: the form hid them, not this edit."""
    known, found = {}, set()
    for question in form_questions(schema):
        if question.get("visibility") == "server" or not visible(question.get("show_if"), known):
            found.add(question["id"])
        elif values.get(question["id"]) is not None:
            known[question["id"]] = values[question["id"]]
    return found


def kept_answers(schema, snapshot, sent, *, unseen=frozenset(), hold_unseen=False):
    """`sent`: the answers of the edit. `unseen`: questions whose stored answer staff do not see.

    Sending back what the form showed changes nothing. For an unseen answer anything sent counts as a change: comparing
    would tell what it says. `hold_unseen`: the edit replaces the whole form, so an unseen answer it does not send stays."""
    questions = {question["id"]: question for question in form_questions(schema)}
    carried = carried_answers(schema, snapshot)
    held, rows, untouched = {}, [], []
    for row in snapshot_rows(snapshot):
        key = row.get("id")
        if key in questions:
            if key in sent and (key in unseen or sent[key] != carried.get(key)):
                continue
            if _fits(schema, questions[key], row, carried.get(key)) and not (hold_unseen and key in unseen):
                untouched.append(row)
                continue
            held[key] = carried.get(key, row.get("value"))
        rows.append(row)
    hidden = _hidden_today(schema, {**carried, **held}) if untouched else set()
    return KeptAnswers(held, (*rows, *(row for row in untouched if row["id"] in hidden)))


def with_kept_answers(snapshot, kept, schema, *, stored, private):
    """The new snapshot with the kept rows in it. `private`: {id: row} of the answers staff could not read before.

    Each kept row says itself whether staff may read it, because its question may be gone for good."""
    new = {row["id"] for row in snapshot_rows(snapshot)}
    kept_rows = {row.get("id"): _noted(row, private) for row in kept.rows if row.get("id") not in new}
    if not kept_rows:
        return snapshot
    fresh = {row["id"]: row for row in snapshot_rows(snapshot)}
    document = snapshot or {"version": 1}
    if versioned(stored) is not None and versioned(snapshot) is None:
        # A version 1 form took the place of a version 2 one: only the older document says who may read its answers.
        document, fresh = versioned(stored), {key: {**row, "shared": True} for key, row in fresh.items()}
    rows, order = {**fresh, **kept_rows}, [question["id"] for question in form_questions(schema)]
    places = [key for key in order if key in rows]
    return {**document, "answers": [rows[key] for key in (*places, *(key for key in rows if key not in order))]}


def _noted(row, private):
    note = private.get(row.get("id"))
    return {**row, "shared": note is None, **({"sensitive": True} if note and note.get("sensitive") else {})}
