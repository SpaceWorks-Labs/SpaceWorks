"""Reading and writing a member's durable answers (decision 7).

`stored_answers` is what the space knows about the member: the durable rows, with the answers of the application
that admitted them filling in any question that has no durable row yet (so members who joined before this feature
are not asked again for what they already said). A stored null is an answer the member withdrew. `record_answers` is the ONE write path; every write is audited
with the changed question keys only (`membership_answer_audit.record_keys`), and a write that changes nothing writes
nothing. Answers are never deleted by a form change.
"""
import json

from django.db import transaction

from apps.makerspaces import membership_answer_audit
from apps.makerspaces.membership_features import membership_feature_on
from apps.member_answers.models import MemberAnswer

NOT_STORED_TYPES = frozenset({"age_at_event", "file"})


def feature_on(space):
    return membership_feature_on(space, "member_answers")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def admission_request(membership):
    """The application that admitted this member (the latest active, admission-managed one), or None."""
    from apps.makerspaces.models import MembershipRequest
    return (MembershipRequest.objects.filter(makerspace_id=membership.makerspace_id, user_id=membership.user_id,
                                             state="active", admission_managed=True)
            .order_by("-decided_at", "-pk").first())


def snapshot_answers(request):
    """{question id: value} from a request's snapshot (join extras and file / derived answers excluded)."""
    from apps.makerspaces.membership_admission_forms import answers_for
    out = {}
    for row in ((answers_for(request) or {}).get("answers", ()) if request is not None else ()):
        if (isinstance(row, dict) and row.get("id") is not None and "value" in row
                and row.get("type") not in NOT_STORED_TYPES):
            out[str(row["id"])] = row["value"]
    return out


def durable_answers(membership):
    return {row.question_key: json.loads(row.value) for row in MemberAnswer.objects.filter(membership=membership)
            if row.value}


def durable_keys(membership):
    """Question keys with a durable row; reads no encrypted value."""
    return set(MemberAnswer.objects.filter(membership=membership).values_list("question_key", flat=True))


def stored_answers(membership, *, request=None):
    values = snapshot_answers(request if request is not None else admission_request(membership))
    values.update(durable_answers(membership))
    return _answered(values)


def _answered(values):
    """Without the withdrawn (null) answers, which also hide the application's older value."""
    return {key: value for key, value in values.items() if value is not None}


def batch_stored_answers(space, question_keys):
    """Use the same durable precedence as stored_answers, limited to the current questions."""
    from apps.makerspaces.models import MembershipRequest

    wanted = {member.pk: keys for member, keys in question_keys.items()}
    values = {pk: {} for pk in wanted}
    rows = MemberAnswer.objects.filter(
        makerspace=space, membership_id__in=wanted, question_key__in=set().union(*wanted.values()),
    )
    for row in rows.iterator(chunk_size=100):
        if row.question_key in wanted[row.membership_id] and (value := row.value):
            values[row.membership_id][row.question_key] = json.loads(value)

    fallback = {member.pk: member.user_id for member, keys in question_keys.items()
                if keys - values[member.pk].keys()}
    requests = (MembershipRequest.objects.filter(
        makerspace=space, user_id__in=fallback.values(), state="active", admission_managed=True,
    ).order_by("user_id", "-decided_at", "-pk").distinct("user_id"))
    snapshots = {request.user_id: snapshot_answers(request) for request in requests}
    for pk, user_id in fallback.items():
        snapshot = snapshots.get(user_id, {})
        for key in wanted[pk] - values[pk].keys():
            if key in snapshot:
                values[pk][key] = snapshot[key]
    return {pk: _answered(answers) for pk, answers in values.items()}


@transaction.atomic
def record_answers(actor, membership, answers, *, source, request=None, via=None, labels=None):
    """Upsert `answers` ({key: value}) on the membership; returns the changed keys. `labels` maps key -> (label, type).

    The membership row serializes concurrent first writes, before any answer row exists."""
    from apps.core.lock_order import lock_makerspaces
    from apps.makerspaces.models import MakerspaceMembership
    lock_makerspaces((membership.makerspace_id,), role="write")
    MakerspaceMembership.objects.select_for_update(no_key=True).get(pk=membership.pk)
    labels = labels or {}
    changed = []
    for key, value in answers.items():
        key, text = str(key)[:64], _encode(value)
        label, kind = labels.get(key, ("", ""))
        row = MemberAnswer.objects.select_for_update().filter(membership=membership, question_key=key).first()
        if row is None:
            MemberAnswer.objects.create(
                makerspace_id=membership.makerspace_id, membership=membership, question_key=key, question_type=kind[:32],
                label=label[:300], value=text, source=source, source_request=request)
        else:
            if row.value == text:
                continue
            row.value, row.source, row.source_request = text, source, request
            row.label, row.question_type = label[:300] or row.label, kind[:32] or row.question_type
            row.save()
        changed.append(key)
    membership_answer_audit.record_keys(actor, membership, changed, via=via or source, request=request)
    return sorted(changed)


def record_from_request(membership, request, *, source, actor=None):
    """Copy a request's snapshot answers onto the membership. Inert while `membership.member_answers` is off."""
    if request is None or not feature_on(membership.makerspace):
        return []
    from apps.makerspaces.membership_admission_forms import answers_for
    rows = (answers_for(request) or {}).get("answers", ())
    labels = {str(r["id"]): (str(r.get("label") or ""), str(r.get("type") or ""))
              for r in rows if isinstance(r, dict) and r.get("id") is not None}
    return record_answers(actor, membership, snapshot_answers(request), source=source, request=request,
                          via="request" if source == "request" else source, labels=labels)
