"""What staff may read of a booking's answers: the rule of an event registration (decisions 2329 and 2358).

A list, an export or a reply names a private answer; finance staff read the sensitive ones one booking at a time
(`views_booking_private_answers.py`). A space keeps no history of its form, so each stored answer says itself whether
its question was open to staff (`shared`) and whether it was sensitive. An older answer without that note is judged by
the form of today, and stays private when its question is gone.
"""
from apps.forms_schema import answer_listing
from apps.forms_schema.answer_listing import private_answers_state
from apps.forms_schema.kept_answers import kept_answers, with_kept_answers
from apps.forms_schema.questions import form_questions, is_versioned
from apps.forms_schema.stored_answers import carried_answers
from apps.forms_schema.validation import validate_answers

__all__ = ["edited_answers", "listed_answers", "private_answers_state", "sensitive_answers", "stored_form_answers"]


def _open_to_staff(question):
    return not question.get("sensitive") and question.get("disclosure", {}).get("organizer", True)


def _rights(form, document):
    same = is_versioned(form) and form.get("form_id") == document.get("form_id")
    live = {question["id"]: question for question in form_questions(form)} if same else {}
    answered = {row["id"]: {"id": row["id"], "sensitive": bool(row.get("sensitive")),
                            "disclosure": {"organizer": row.get("shared", row["id"] in live)}}
                for row in answer_listing.snapshot_rows(document) if "id" in row}
    return answer_listing.reading_rights(answered.values(), {**answered, **live}.values())


def listed_answers(booking):
    document = answer_listing.versioned(booking.custom_answers)
    if document is None:
        return booking.custom_answers
    return answer_listing.listed(document, _rights(booking.space.custom_form, document))


def sensitive_answers(booking):
    """The text of the sensitive answers of ONE booking. The caller authorizes finance and audits the look."""
    document = answer_listing.versioned(booking.custom_answers)
    return [] if document is None else answer_listing.finance_rows(document, _rights(booking.space.custom_form, document))


def _noted(form, snapshot):
    if answer_listing.versioned(snapshot) is None:
        return snapshot
    shared = {question["id"]: bool(_open_to_staff(question)) for question in form_questions(form)}
    return {**snapshot, "answers": [{**row, "shared": shared[row["id"]]} for row in snapshot["answers"]]}


def stored_form_answers(form, raw):
    """Validate the answers of a new booking; each keeps the promise its question made."""
    return _noted(form, validate_answers(form, raw))


def edited_answers(form, booking, sent):
    """Staff send every answer they see. One they do not see stays as stored unless they send a new one (`null` clears
    it), and is never compared with what they send: a refusal would tell what it says. An answer the form of today no
    longer takes stays as stored too (decision 2479)."""
    private = {row["id"]: row for row in answer_listing.snapshot_rows(listed_answers(booking)) if row.get("withheld")}
    if not isinstance(sent, (dict, type(None))):
        return stored_form_answers(form, sent)
    sent, stored = sent or {}, booking.custom_answers
    untouched = kept_answers(form, stored, sent, unseen=private.keys(), hold_unseen=not is_versioned(form))
    given = {key: value for key, value in sent.items() if key not in untouched.held}
    if not is_versioned(form):
        asked = [question for question in form_questions(form) if question["id"] not in untouched.held]
        return with_kept_answers(validate_answers(asked or None, given), untouched, form, stored=stored, private=private)
    kept = {key: value for key, value in carried_answers(form, stored).items()
            if key in private and key not in sent and key not in untouched.held}
    snapshot = _noted(form, validate_answers(form, {**kept, **given}, uncompared=frozenset(kept), held=untouched.held))
    snapshot = with_kept_answers(snapshot, untouched, form, stored=stored, private=private)
    # A question made public later never opens the answer given while it was private.
    return {**snapshot, "answers": [
        {**row, "shared": False, **({"sensitive": True} if private[row["id"]].get("sensitive") else {})}
        if row["id"] in kept else row for row in snapshot["answers"]]}
