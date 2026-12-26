"""Who recorded an erasure request for a person, and since when the person knows (decision 2364).

Both are read from what already proves them: the audit entry of the recording, and a notice that was sent or shown to the person.
"""
from django.db.models import Min
from django.db.models.functions import Coalesce

from apps.accounts.rbac import Action
from apps.audit.models import AuditLog
from apps.makerspaces.colleague_names import staff_name

RECORDED = "membership.erasure_recorded"


def recorded_origins(rows, makerspace_id, reader):
    """`{request id: {"recorded_by": name, "told_at": when or None}}` for the requests staff recorded among `rows`.

    `reader` is who the list is for: a colleague they may not know is "A colleague" (decision 2375).
    """
    from apps.integrations.models_contract import NotificationDelivery
    from apps.makerspaces.models import MembershipErasureRequest
    from apps.makerspaces.notifications_l4 import ERASURE_SOURCE
    ids = [str(row.pk) for row in rows]
    if not ids:
        return {}
    entries = AuditLog.objects.select_related("actor").filter(
        makerspace_id=makerspace_id, action=RECORDED, target_type=MembershipErasureRequest._meta.label_lower,
        target_id__in=ids)
    told = dict(NotificationDelivery.objects.filter(
        makerspace_id=makerspace_id, state__in=("sent", "delivered", "read"), envelope__source_kind=ERASURE_SOURCE,
        envelope__event="erasure_recorded", envelope__source_id__in=ids,
    ).order_by().values_list("envelope__source_id").annotate(
        first=Min(Coalesce("sent_at", "delivered_at", "read_at", "accepted_at"))))
    page = {"actor": reader}
    return {int(entry.target_id): {
        "recorded_by": staff_name(page, makerspace_id, (Action.MANAGE_MEMBERS,), entry.actor,
                                  (entry.actor.display_name or entry.actor.username) if entry.actor else ""),
        "told_at": told.get(entry.target_id),
    } for entry in entries}
