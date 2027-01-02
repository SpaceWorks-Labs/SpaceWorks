"""Is a member's record complete against the CURRENT form? (decision 10)

One member: `member_status`. Many members (the staff filter, the smart-group condition, the reminder sweep):
`incomplete_ids`, which loads the current forms and answer values in batches.

Inert while `membership.member_answers` is off: nobody is incomplete, nothing is asked.
"""
from itertools import islice

from apps.member_answers import requirements, store

MAX_CANDIDATES = 5000


class TooManyMembers(Exception):
    """The caller asked for more members than one bounded decrypting pass may read."""


def _plans_by_membership(space, membership_ids):
    from apps.makerspaces.models_membership_terms import MembershipTerm
    plans = {}
    terms = (MembershipTerm.objects.filter(membership_id__in=membership_ids).exclude(status="cancelled")
             .select_related("plan").order_by("membership_id", "-ends_at", "-pk").distinct("membership_id"))
    for term in terms:
        plans.setdefault(term.membership_id, term.plan)
    return plans


def _has_required_questions(schema):
    return any(q.get("required") and q.get("type") not in requirements.NOT_MEMBER_TYPED
               for q in requirements.questions_of(schema))


def member_status(membership):
    """{complete, missing: [{id, label, type}], schema, answers} for one membership (None schema = nothing asked)."""
    space = membership.makerspace
    schema = requirements.form_for(space, requirements.current_plan(membership)) if store.feature_on(space) else None
    answers = store.stored_answers(membership) if schema else {}
    missing = requirements.missing_questions(schema, answers) if schema else []
    # What the member is shown back: only answers to questions of the member-visible form (a staff-only question's
    # answer, copied from the application snapshot, is never returned to the member).
    shown = {q["id"] for q in requirements.questions_of(schema)}
    return {"complete": not missing, "schema": requirements.details_schema(schema),
            "answers": {key: value for key, value in answers.items() if key in shown},
            "missing": [{"id": q["id"], "label": q.get("label", ""), "type": q.get("type", "")} for q in missing]}


def is_complete(membership):
    return member_status(membership)["complete"]


def incomplete_ids(space, memberships):
    """The ids (among `memberships`, an iterable of `MakerspaceMembership`) whose details are incomplete."""
    if not store.feature_on(space):
        return set()
    rows = list(islice(memberships, MAX_CANDIDATES + 1))
    if len(rows) > MAX_CANDIDATES:
        raise TooManyMembers()
    rows = [row for row in rows if row.makerspace_id == space.pk]
    if not rows:
        return set()
    plans = _plans_by_membership(space, [m.pk for m in rows])
    forms, candidates, question_keys = {}, {}, {}
    for membership in rows:
        plan = plans.get(membership.pk)
        pid = plan.pk if plan is not None else None
        if pid not in forms:
            schema = requirements.form_for(space, plan)
            keys = {q["id"] for q in requirements.questions_of(schema)
                    if q.get("type") not in requirements.NOT_MEMBER_TYPED}
            forms[pid] = (schema, keys) if _has_required_questions(schema) else (None, set())
        schema, keys = forms[pid]
        if schema is not None:
            candidates[membership.pk] = schema
            question_keys[membership] = keys
    if not candidates:
        return set()
    answers = store.batch_stored_answers(space, question_keys)
    return {pk for pk, schema in candidates.items()
            if requirements.missing_questions(schema, answers[pk])}
