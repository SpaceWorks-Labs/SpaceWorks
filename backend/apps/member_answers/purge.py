"""What a purge of `membership.member_answers` removes, and per-member erasure.

`erase_for_membership` is used by the per-space erasure (membership_erasure.anonymise) and the account-deletion scrub:
it removes the member's durable answers and reminder row and writes the keys-only audit entry for the removed answers.
"""
from apps.member_answers.models import MemberAnswer, MemberDetailsReminder


def module_delete(makerspace):
    from apps.makerspaces.module_purge_collectors_single_model import _delete
    labels, total = frozenset(), 0
    for model in (MemberAnswer, MemberDetailsReminder):
        count, model_labels = _delete(model.objects.filter(makerspace=makerspace))
        labels, total = labels | model_labels, total + count
    return total, labels


def preview(makerspace):
    return {"member_answers": MemberAnswer.objects.filter(makerspace=makerspace).count(),
            "member_details_reminders": MemberDetailsReminder.objects.filter(makerspace=makerspace).count()}


def erase_for_membership(membership, *, via, actor=None):
    """Delete one membership's durable answers and reminder state; audited with the removed keys only."""
    from apps.makerspaces import membership_answer_audit
    keys = list(MemberAnswer.objects.filter(membership=membership).values_list("question_key", flat=True))
    MemberAnswer.objects.filter(membership=membership).delete()
    MemberDetailsReminder.objects.filter(membership=membership).delete()
    membership_answer_audit.record_keys(actor, membership, keys, via=via)
    return keys
