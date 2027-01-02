"""The audit entry for each attempt to put back or roll back the files of a server restore."""

from contextlib import contextmanager

from apps.audit import services as audit


@contextmanager
def audit_object_attempt(restore, *, rollback=False):
    try:
        yield
    except Exception:
        _record_object_attempt(restore, "failed", rollback=rollback)
        raise
    else:
        _record_object_attempt(restore, "succeeded", rollback=rollback)


def _record_object_attempt(restore, outcome, *, rollback):
    if rollback:
        audit.record(restore.requested_by, "backup.rollback_objects_attempted", target=restore,
                     meta={"outcome": outcome})
    else:
        audit.record(restore.requested_by, "backup.restore_objects_attempted", target=restore,
                     meta={"outcome": outcome})
