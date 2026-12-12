"""Capability purge plans for decision 980 (COMP-4): superadmin-only, previewed, audited.

* `notifications.notice_board` -- notices and their dismissals.
* `membership.freeze` -- pause records. Terms stay where they are (a purge never moves an end date).
* `membership.lost_found` -- lost-and-found items.
"""


def _delete(models):
    def run(space, cursor):
        from .module_purge_collectors_single_model import _counts, _delete as delete_rows
        count, labels = 0, frozenset()
        for model in models():
            rows, model_labels = delete_rows(model.objects.filter(makerspace=space))
            count, labels = count + rows, labels | model_labels
        return _counts(model_labels=labels, rows=count)
    return run


def _notice_models():
    from apps.notifications.models_notices import SpaceNotice, SpaceNoticeDismissal
    return (SpaceNoticeDismissal, SpaceNotice)


def _freeze_models():
    from .models_membership_freeze import MembershipFreeze
    return (MembershipFreeze,)


def _lost_found_models():
    from .models_lost_found import LostFoundItem
    return (LostFoundItem,)


def _preview(models):
    def run(space):
        return {model._meta.model_name: model.objects.filter(makerspace=space).count() for model in models()}
    return run


def plans(plan):
    return (
        plan("notifications.notice_board", "Space notices and their dismissals.",
             _delete(_notice_models), _preview(_notice_models)),
        plan("membership.freeze", "Membership pause records. Terms keep their current dates.",
             _delete(_freeze_models), _preview(_freeze_models)),
        plan("membership.lost_found", "Lost-and-found items.", _delete(_lost_found_models),
             _preview(_lost_found_models)),
    )
