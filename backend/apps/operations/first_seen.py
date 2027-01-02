"""When this deployment first looked for something that has not happened yet.

A task, or a backup, that never ran has no timestamp. Counting its age from zero alarms a server
installed a minute ago, so it counts from the first time anybody asked. Kept in ``PeriodicTaskRun``
under a prefix no task name uses, so it survives restarts and is shared by every process.
"""
from django.utils import timezone

from apps.operations.models_scheduling import PeriodicTaskRun

PREFIX = "first-seen:"


def first_seen(keys, now=None):
    """``{key: datetime}``; a key asked for the first time is stamped ``now`` and never restamped."""
    now = now or timezone.now()
    names = [PREFIX + key for key in keys]
    found = dict(PeriodicTaskRun.objects.filter(name__in=names).values_list("name", "last_run_at"))
    missing = [name for name in names if name not in found]
    if missing:
        PeriodicTaskRun.objects.bulk_create(
            [PeriodicTaskRun(name=name, last_run_at=now) for name in missing], ignore_conflicts=True)
    return {name[len(PREFIX):]: found.get(name, now) for name in names}
