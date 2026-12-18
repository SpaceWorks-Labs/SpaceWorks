"""Audit of every change to a member's application / form answers (decision 960, item 8).

The audit entry carries the member id and the CHANGED FIELD KEYS ONLY -- never a value: answers are
personal data (the snapshot is scoped-PII encrypted), and an audit row is retained far longer than
the answers. Keys are the form's question ids plus `join_fields.<name>` for the join-form extras
(phone, state_code, photo); neither is personal data. A write that changes nothing writes nothing.

Every code path that writes `MembershipRequest.application_answers` calls `record_change` in the same
transaction: the first submission (`membership_admission._prepare`), the applicant's resubmission,
the join-form extras, the renewal re-ask, and erasure.
"""
import json

from apps.audit import services as audit

ACTION = "membership.answers_changed"


def _fingerprints(text):
    """{key: canonical JSON of that key's value}; unreadable or empty text has no keys."""
    if not text:
        return {}
    try:
        snapshot = json.loads(text)
    except (ValueError, TypeError):
        return {}
    if not isinstance(snapshot, dict):
        return {}
    keys = {}
    answers = snapshot.get("answers")
    for index, answer in enumerate(answers if isinstance(answers, list) else ()):
        if isinstance(answer, dict):
            # An entry without an id is keyed by its position so a changed value still produces an audit row.
            name = str(answer["id"]) if answer.get("id") is not None else f"#{index}"
            keys[name] = json.dumps(answer.get("value"), sort_keys=True, ensure_ascii=False)
    extras = snapshot.get("join_fields")
    for name, value in (extras.items() if isinstance(extras, dict) else ()):
        if isinstance(value, dict):  # `applied` is bookkeeping about the stored photo, not an answer change
            value = {k: v for k, v in value.items() if k != "applied"}
        keys[f"join_fields.{name}"] = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return keys


def changed_keys(old_text, new_text):
    old, new = _fingerprints(old_text), _fingerprints(new_text)
    return sorted(key for key in old.keys() | new.keys() if old.get(key) != new.get(key))


def record_change(actor, row, old_text, new_text, *, via):
    """Write the audit entry for an answers write; returns the changed keys (empty = nothing written)."""
    keys = changed_keys(old_text, new_text)
    if keys:
        audit.record(actor, "membership.answers_changed", makerspace=row.makerspace, target=row,
                     meta={"member_id": row.user_id, "request_id": row.pk, "via": via, "changed_keys": keys})
    return keys


def record_keys(actor, membership, keys, *, via, request=None):
    """The same audit entry for a write to the DURABLE member answers (`apps.member_answers`): changed question keys
    only, never a value. The target is the membership; a driving request, when there is one, is named by id."""
    keys = sorted(set(keys))
    if keys:
        meta = {"member_id": membership.user_id, "via": via, "changed_keys": keys}
        if request is not None:
            meta["request_id"] = request.pk
        audit.record(actor, "membership.answers_changed", makerspace=membership.makerspace, target=membership, meta=meta)
    return keys
