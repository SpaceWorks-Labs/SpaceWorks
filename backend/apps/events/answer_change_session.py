"""Which answers staff may change in which session (decision 2474).

A sensitive answer is read in a full browser session only (`views_registration_private_answers.py`), so nothing else may
replace, clear or drop it either. The refusal is worked out from the FORM, never from what this person answered: it reads
the same whether an answer is stored or not, and it names no question.
"""
from django.utils.translation import gettext

from apps.forms_schema.questions import form_questions
from apps.payments.payout_session import full_session, require_full_session

from .registration_answers_read import editable_answers


def _asked_by(condition):
    """The questions one `show_if` looks at."""
    if not condition:
        return set()
    if "field_id" in condition:
        return {condition["field_id"]}
    return set().union(*(_asked_by(child) for child in (*condition.get("all", ()), *condition.get("any", ()))))


def _private_questions(event):
    """Sensitive today, or in any earlier version of this form: its answers were given under that promise."""
    from .programme.form_models import EventFormRevision
    form = event.custom_form
    earlier = EventFormRevision.objects.filter(
        event_id=event.pk, form_key__in=("registration", "application"), schema__form_id=form["form_id"],
    ).values_list("schema", flat=True)
    return {question["id"] for schema in (*earlier, form) for question in form_questions(schema) if question.get("sensitive")}


def _deciding_questions(event, private):
    """Ordinary questions that show or hide a private one, directly or through another question: changing such an
    answer can drop the private answer behind it."""
    shown_by = {question["id"]: _asked_by(question.get("show_if")) for question in form_questions(event.custom_form)}
    found, open_ids = set(), set(private)
    while open_ids:
        asked = set().union(*(shown_by.get(question_id, set()) for question_id in open_ids))
        open_ids = asked - found
        found |= open_ids
    return found - private


def require_answer_session(request, registration, form_payload):
    """Refuse a change that touches a private answer, unless it comes from a full browser session."""
    if full_session(request) or not form_payload:
        return  # a version 1 form has no private questions
    answers, derivations = form_payload.get("answers"), form_payload.get("derivations")
    answers = answers if isinstance(answers, dict) else {}
    sent = {*answers, *(derivations if isinstance(derivations, dict) else ())}
    private = _private_questions(registration.event)
    touched = sent & private
    deciding = sent & _deciding_questions(registration.event, private)
    if deciding and not touched:
        shown = editable_answers(registration, for_staff=True)["answers"]
        touched = {question_id for question_id in deciding if answers.get(question_id) != shown.get(question_id)}
    if touched:
        require_full_session(request, gettext("A private answer can only be changed in the browser."))
