"""Capability purge plan for `safety.tagout` (superadmin-only, previewed, audited).

Deletes the space's tag-out periods only. Maintenance and offline downtime, and the machines, stay.
"""


def _tagout_delete(space, cursor):
    from apps.machines.models import MachineDowntime
    from .module_purge_collectors_single_model import _counts, _delete
    rows, labels = _delete(MachineDowntime.objects.filter(makerspace=space, kind="tagout"))
    return _counts(model_labels=labels, tagouts=rows)


def _tagout_preview(space):
    from apps.machines.models import MachineDowntime
    return {"tagouts": MachineDowntime.objects.filter(makerspace=space, kind="tagout").count()}


def plans(plan):
    return (plan("safety.tagout", "Tag-out periods (the safety hold history). Machines and other downtime stay.",
                 _tagout_delete, _tagout_preview),)
