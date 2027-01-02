"""What staff may read of a registration's answers (decision 2329).

A list, an export or a notice says THAT a private answer exists, never its text. The rule is the one the form
promises the person ("Only you and finance can see this answer", `forms_schema/sensitive_policy.py`):

* an answer staff may read in a list was open to organisers both when it was given and today;
* a sensitive answer is read one registration at a time, by staff who read this space's finance, and each look
  is audited (`views_registration_private_answers.py`);
* any other answer the person did not share with organisers stays with its owner.

Version 1 forms have no private questions, so their answers pass unchanged.
"""
from apps.forms_schema import answer_listing
from apps.forms_schema.answer_listing import private_answers_state, snapshot_rows
from apps.forms_schema.questions import form_questions

__all__ = ["hidden_answers", "hidden_births", "listed_answers", "private_answers_state", "sensitive_answers", "withheld_ids"]


def _revisions(event, document, memo):
    """{revision: schema} needed to judge these answers. The history is read only when the live form does not
    explain them all, and then once for a whole list."""
    form_id, live = document.get("form_id"), event.custom_form
    current = {live["revision"]: live} if isinstance(live, dict) and live.get("form_id") == form_id else {}
    if document.get("form_revision") in current:
        asked = {question["id"] for question in live["questions"]}
        if {row.get("id") for row in snapshot_rows(document)} <= asked:
            return current
    key = (event.pk, form_id)
    if key not in memo:
        from .programme.form_models import EventFormRevision
        memo[key] = {row["revision"]: row for row in EventFormRevision.objects.filter(
            event_id=event.pk, form_key__in=("registration", "application"), schema__form_id=form_id,
        ).values_list("schema", flat=True)}
    return {**memo[key], **current}


def _policy(event, document, memo):
    """(ids staff may read in a list, ids finance may read), by the form's own disclosure rule.

    The rule compares the question as it was answered with the question today. A question that left the form since
    is judged as it last stood; one that cannot be found at all is in neither set, so its answer stays private.
    """
    revisions = _revisions(event, document, memo)
    # A kept answer to a question of no known form, such as one of an older version 1 form, says itself who reads it.
    open_rows = {row.get("id") for row in snapshot_rows(document) if row.get("shared") is True}
    if not revisions:
        return open_rows, set()
    known = {}
    for number in sorted(revisions):
        known.update({question["id"]: question for question in revisions[number]["questions"]})
    answered = revisions.get(document.get("form_revision"), {"questions": []})["questions"]
    earlier = {**known, **{question["id"]: question for question in answered}}
    shared, private = answer_listing.reading_rights(earlier.values(), known.values())
    return shared | (open_rows - set(known)), private


def listed_answers(event, snapshot, memo=None):
    """The answers for a list: a private one keeps its question and says `withheld`, without its text."""
    document = answer_listing.versioned(snapshot)
    if document is None:
        return snapshot
    return answer_listing.listed(document, _policy(event, document, {} if memo is None else memo))


def withheld_ids(event, snapshot):
    return answer_listing.withheld_ids(listed_answers(event, snapshot))


def sensitive_answers(event, snapshot):
    """The text of the sensitive answers of ONE registration. The caller authorizes finance and audits the look."""
    document = answer_listing.versioned(snapshot)
    return [] if document is None else answer_listing.finance_rows(document, _policy(event, document, {}))


def hidden_answers(event, snapshot):
    """The questions whose stored answer staff do not see, and so never compare with one they send (decision 2331)."""
    questions = form_questions(event.custom_form)
    return withheld_ids(event, snapshot) | {question["id"] for question in questions if question.get("sensitive")}


def hidden_births(event, snapshot):
    """The birth date questions a guess could be tested on: beside an age, or where a birth date is stored unseen."""
    questions = form_questions(event.custom_form)
    births = {question["id"] for question in questions if question.get("type") == "date_of_birth"}
    aged = any(question.get("type") == "age_at_event" for question in questions)
    return births if aged or births & hidden_answers(event, snapshot) else set()
