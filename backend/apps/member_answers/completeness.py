"""Is a member's record complete against the CURRENT form? (decision 10)

One member: `member_status`. Many members (the staff filter, the smart-group condition, the reminder sweep):
`incomplete_ids`, which only decrypts an answer for a member whose plain question keys do not already cover the
required ones, so a space where everyone is complete costs one query per plan and no decryption.

Inert while `membership.member_answers` is off: nobody is incomplete, nothing is asked.
"""
from collections import defaultdict

from apps.member_answers import requirements, store

MAX_CANDIDATES = 5000


class TooManyMembers(Exception):
    """The caller asked for more members than one bounded decrypting pass may read."""


def _plans_by_membership(space, membership_ids):
    from apps.makerspaces.models_membership_terms import MembershipTerm
    plans = {}
    terms = (MembershipTerm.objects.filter(membership_id__in=membership_ids).exclude(status="cancelled")
             .select_related("plan").order_by("membership_id", "-ends_at", "-pk"))
    for term in terms:
        plans.setdefault(term.membership_id, term.plan)
    return plans


def _conditional(schema):
    return any(q.get("show_if") for q in requirements.questions_of(schema))


def _required_ids(schema):
    return {q["id"] for q in requirements.questions_of(schema)
            if q.get("required") and q.get("type") not in requirements.NOT_MEMBER_TYPED}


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
    rows = list(memberships)
    if len(rows) > MAX_CANDIDATES:
        raise TooManyMembers()
    plans = _plans_by_membership(space, [m.pk for m in rows])
    forms, have = {}, defaultdict(set)
    for membership_id, key in store.MemberAnswer.objects.filter(
            membership_id__in=[m.pk for m in rows]).values_list("membership_id", "question_key"):
        have[membership_id].add(key)
    out = set()
    for membership in rows:
        plan = plans.get(membership.pk)
        pid = plan.pk if plan is not None else None
        if pid not in forms:
            schema = requirements.form_for(space, plan)
            forms[pid] = (schema, _required_ids(schema), _conditional(schema))
        schema, required, conditional = forms[pid]
        if not required:
            continue
        if not conditional and required <= have[membership.pk]:
            continue
        if requirements.missing_questions(schema, store.stored_answers(membership)):
            out.add(membership.pk)
    return out
