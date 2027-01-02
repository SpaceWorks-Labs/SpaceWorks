"""Capability purge plan for decision 960: `membership.groupings` (superadmin-only, previewed, audited).

Deletes dimensions, values, member/request values, staff grouping scopes and smart groups. Members, plans, staff roles
and payments stay; grouping-scoped staff become space-wide again because their scope row goes.
"""


def _delete(space, cursor):
    from apps.groupings.purge import module_delete
    from .module_purge_collectors_single_model import _counts
    count, labels = module_delete(space)
    return _counts(model_labels=labels, grouping_rows=count)


def _preview(space):
    from apps.groupings.purge import preview
    return preview(space)


def plans(plan):
    return (
        plan("membership.groupings", "Grouping dimensions, values, member values, staff grouping scopes and smart "
             "groups. Members, plans and payments stay; scoped staff become space-wide again.", _delete, _preview),
    )
