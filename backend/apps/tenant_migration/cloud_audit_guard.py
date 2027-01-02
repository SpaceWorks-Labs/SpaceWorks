"""Publication and external anchor proof share one retained Django session."""
from functools import wraps


def lock_publication_audit_scope(makerspace_id):
    """The audit scope alone (level 0): publication then takes the space row itself, at full strength.

    ``audit.batches._scope_lock`` also takes KEY SHARE on that row, which could not be upgraded afterwards."""
    from config.cloud_database.session import current_session
    from apps.core.lock_order import lock_audit_scope

    session = current_session()
    if session is not None:
        session.assert_valid()
    lock_audit_scope(makerspace_id)


def capture_scope(callback):
    @wraps(callback)
    def guarded(capture_id, *args, **kwargs):
        from apps.audit.batches import scope_session_lock
        from .models import TenantDumpCapture
        space = TenantDumpCapture.objects.values_list("makerspace_id", flat=True).get(pk=capture_id)
        with scope_session_lock(space) as guard:
            result = callback(capture_id, *args, **kwargs)
            guard.assert_valid()
            return result
    return guarded
