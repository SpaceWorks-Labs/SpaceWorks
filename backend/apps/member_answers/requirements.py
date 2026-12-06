"""What a member's space CURRENTLY asks (decision 10): the required questions of the form their plan uses.

Completeness is a comparison, never a flag: the stored answers (`store.stored_answers`) against the questions that are
required and visible NOW in the space's / plan's form. Adding a required question therefore marks every member who has
no answer for it incomplete, and removing or relaxing one clears them -- nothing needs a migration.

Questions the member cannot type are never required of them: files, derived ages, and staff-only (`visibility:
server`, already removed by `public_schema`). A conditional question counts only when its `show_if` holds over the
member's own earlier answers, exactly like the join form's own validator.
"""
import copy

from apps.forms_schema.answers_v2 import unanswered
from apps.forms_schema.conditions import visible

NOT_MEMBER_TYPED = frozenset({"file", "age_at_event"})


def questions_of(schema):
    """The question list of a v1 (list) or v2 (dict) schema; `[]` for none."""
    if isinstance(schema, dict):
        return [q for q in schema.get("questions", ()) if isinstance(q, dict)]
    return [q for q in (schema or ()) if isinstance(q, dict)]


def form_for(space, plan):
    """The member-visible application form the plan's join uses (None when the space asks nothing)."""
    from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for
    from apps.makerspaces.membership_plan_policy import plan_policy, public_schema
    schema = application_schema_for(space, plan_policy(space, plan, settings_for(space)))
    return public_schema(schema) if schema else None


def details_schema(schema):
    """The form a member completes on the task page: as `form_for`, with non-typeable questions made optional so the
    validator never demands a file or a derived age of someone filling in details."""
    if not schema:
        return None
    copied = copy.deepcopy(schema)
    for question in questions_of(copied):
        if question.get("type") in NOT_MEMBER_TYPED:
            question["required"] = False
    return copied


def current_plan(membership):
    """The plan the member's latest live term is on (their form follows it); None -> the space's own form."""
    from apps.makerspaces.models_membership_terms import MembershipTerm
    term = (MembershipTerm.objects.filter(membership=membership).exclude(status="cancelled")
            .select_related("plan").order_by("-ends_at", "-pk").first())
    return term.plan if term is not None else None


def missing_questions(schema, stored):
    """The required, currently visible questions with no answer in `stored` ({key: value}), in form order."""
    values, missing = {}, []
    for question in questions_of(schema):
        if question.get("type") in NOT_MEMBER_TYPED or not visible(question.get("show_if"), values):
            continue
        value = stored.get(question["id"])
        answered = not unanswered(value) and value not in ({"option_ids": []}, [])
        if answered:
            values[question["id"]] = value
        elif question.get("required"):
            missing.append(question)
    return missing
