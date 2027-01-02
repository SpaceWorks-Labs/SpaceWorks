"""Decision 960 (item 4): the facts a smart-group leaf is matched against, and the leaf matchers shared by the pure
evaluator and the queryset compiler (so the two can never disagree).

The two facts that live inside encrypted columns -- join-form answers and the birth date -- cannot be filtered in SQL.
`answer_and_age_facts` loads them for a given set of members in two queries; the compiler turns the matching ids into
`pk__in`, the evaluator reads one member's. Sensitive answers are never loaded, so no condition can match on one.
"""
from collections import namedtuple
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone as dt_timezone


@dataclass
class Facts:
    status: str = "active"
    plan_id: int | None = None
    ends_at: datetime | None = None
    created_at: datetime | None = None
    unit_path: str | None = None
    grouping: dict = field(default_factory=dict)  # dimension id -> value path
    answers: dict = field(default_factory=dict)   # question id -> str | list[str]
    age: int | None = None
    membership: object = None  # the member itself, for leaves another app registered (`smart_extra`)
    private_facts: Callable[[], tuple[dict, int | None]] | None = None


def day_bounds(day, space=None):
    """[start, end) of an ISO date: the SPACE's local calendar day (decision 627; 23/25 h on a DST day), UTC only without a space."""
    if space is not None:
        from apps.makerspaces.local_time import local_day_bounds
        return local_day_bounds(space, date.fromisoformat(day))
    start = datetime.combine(date.fromisoformat(day), time.min, tzinfo=dt_timezone.utc)
    return start, start + timedelta(days=1)


def date_window(op, value, now, space=None):
    """(lower, upper) instants (either may be None, bounds inclusive) for a date leaf."""
    if op == "before":
        return None, day_bounds(value, space)[0] - timedelta(microseconds=1)
    if op == "after":
        return day_bounds(value, space)[1], None
    if op == "within_last_days":
        return now - timedelta(days=value), now
    return now, now + timedelta(days=value)


def match_date(instant, op, value, now, space=None):
    if instant is None:
        return False
    low, high = date_window(op, value, now, space)
    return (low is None or instant >= low) and (high is None or instant <= high)


def scalar(value):
    if isinstance(value, dict):
        value = value.get("option_id", value.get("option_ids", ""))
    if isinstance(value, list):
        return [str(item) for item in value]
    return "" if value is None else str(value)


def match_answer(answers, leaf):
    got = answers.get(leaf["key"])
    parts = got if isinstance(got, list) else [got]
    op = leaf["op"]
    if op == "not_empty":
        return any(part not in (None, "") for part in parts)
    if got is None:
        return False
    if op == "eq":
        return leaf["value"] in parts
    if op == "in":
        return any(part in leaf["value"] for part in parts)
    return any(leaf["value"].casefold() in part.casefold() for part in parts if isinstance(part, str))


def match_age(age, leaf):
    if age is None:
        return False
    value = leaf["value"]
    return {"eq": age == value, "gt": age > value, "gte": age >= value, "lt": age < value,
            "lte": age <= value}[leaf["op"]]


def answer_and_age_facts(space, pairs, today):
    """{membership_id: (answers dict, age | None)} for `pairs` = [(membership_id, user_id)]."""
    from apps.makerspaces.membership_admission_forms import answers_for
    from apps.makerspaces.minors import years_since
    from apps.makerspaces.models import MembershipRequest
    from apps.makerspaces.models_minors import MinorProfile
    by_user = {}
    for membership_id, user_id in pairs:
        by_user.setdefault(user_id, []).append(membership_id)
    latest = {}
    for row in MembershipRequest.objects.filter(makerspace=space, user_id__in=list(by_user), state="active",
                                                admission_managed=True).order_by("pk"):
        latest[row.user_id] = row
    births = {}
    for profile in MinorProfile.objects.filter(makerspace=space, user_id__in=list(by_user)):
        if profile.date_of_birth:
            births[profile.user_id] = profile.date_of_birth
    stored = _current_answers(space, pairs, latest)
    out = {}
    for user_id, membership_ids in by_user.items():
        answers, born = {}, births.get(user_id)
        snapshot = answers_for(latest[user_id]) if user_id in latest else None
        for row in (snapshot or {}).get("answers", []):
            if not isinstance(row, dict) or row.get("sensitive") or "id" not in row:
                continue
            if row.get("type") == "date_of_birth" and isinstance(row.get("value"), str):
                born = born or row["value"]
                continue
            answers[str(row["id"])] = scalar(row.get("value"))
        try:
            age = years_since(born, today, space) if born else None
        except ValueError:
            age = None
        for membership_id in membership_ids:
            current = answers
            if stored is not None:
                current = {key: scalar(stored[membership_id][key]) for key in answers if key in stored[membership_id]}
            out[membership_id] = (current, age)
    return out


def _current_answers(space, pairs, latest):
    """With `membership.member_answers` on: the stored answer of every admission question, withdrawn ones
    left out. None with the switch off (the application itself is read)."""
    from apps.member_answers import store

    if not store.feature_on(space):
        return None
    member = namedtuple("Member", "pk user_id")
    keys = {}
    for membership_id, user_id in pairs:
        snapshot = store.snapshot_answers(latest.get(user_id))
        keys[member(membership_id, user_id)] = set(snapshot)
    return store.batch_stored_answers(space, keys)
