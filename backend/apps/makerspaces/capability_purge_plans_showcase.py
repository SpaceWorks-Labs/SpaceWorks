"""Capability purge plan for `membership.showcase`: this space's staff hides only.

Members' skills and projects are account-level profile data and are never deleted by a space purge.
"""


def _preview(space):
    from .models_showcase import ShowcaseHide
    return {"hides": ShowcaseHide.objects.filter(makerspace=space).count()}


def _delete(space, cursor):
    from .models_showcase import ShowcaseHide
    from .module_purge_collectors_single_model import _counts, _delete as delete
    count, labels = delete(ShowcaseHide.objects.filter(makerspace=space))
    return _counts(model_labels=labels, hides=count)


def plans(plan):
    return (
        plan("membership.showcase", "This space's staff hides on skills and projects. Members' own skills and "
             "projects are account-level and stay.", _delete, _preview),
    )
