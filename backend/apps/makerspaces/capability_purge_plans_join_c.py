"""Capability purge plan for `membership.member_answers` (superadmin-only, previewed, audited).

Deletes the durable answers and the reminder bookkeeping. Members, their join-request snapshots, plans and payments stay.
"""

from apps.makerspaces.constants import MEMBER_ANSWERS_FEATURE


def _delete(space, cursor):
    from apps.member_answers.purge import module_delete
    from .module_purge_collectors_single_model import _counts
    count, labels = module_delete(space)
    return _counts(model_labels=labels, member_answer_rows=count)


def _preview(space):
    from apps.member_answers.purge import preview
    return preview(space)


def plans(plan):
    return (
        plan(MEMBER_ANSWERS_FEATURE, "Durable member answers and details-reminder bookkeeping. Members, their "
             "join-request snapshots, plans and payments stay.", _delete, _preview),
    )
