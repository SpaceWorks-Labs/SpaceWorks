"""Who did something, and when, for a one-space restore: read from the audit log, which is kept live and never changed."""

from apps.accounts.models import User
from apps.accounts.staff_identity import actor_ids_for
from apps.audit.models import AuditLog


def acts(makerspace_id, label, actions, *, since=None):
    """The entries about this space's ``label`` rows, oldest first: target_id, action, actor_id, created_at, meta."""
    rows = AuditLog.objects.filter(makerspace_id=makerspace_id, target_type=label.lower(), action__in=actions)
    if since is not None:
        rows = rows.filter(created_at__gt=since)
    return list(rows.order_by("created_at", "pk").values("target_id", "action", "actor_id", "created_at", "meta"))


def same_person(actor_id, user_id):
    """Whether this actor is that person, also under an account that was merged into theirs."""
    if not actor_id or not user_id:
        return False
    return int(actor_id) == int(user_id) or int(actor_id) in actor_ids_for(User(pk=int(user_id)))
