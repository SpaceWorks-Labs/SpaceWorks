""""You were granted a staff role": a private notice to the person (in-app + email).

Sent after a grant, a restore and an accepted staff invitation commit, through the
personal envelope pipeline (the person's own channel choices; stream ``accounts``). The
live source check re-reads the staff row at send time, so a notice for a row revoked in
the meantime is dropped. Delivery failures never touch the role change.
"""

import hashlib

from django.db import transaction
from apps.integrations.fanout_jobs import deferred_fanout

SOURCE = "accounts.staff_role"
EVENT = "staff_role_granted"


def _row(envelope):
    from apps.makerspaces.models import MakerspaceMembership
    return MakerspaceMembership.staff_tracks.select_related("user", "makerspace").filter(
        pk=envelope.source_id, makerspace_id=envelope.makerspace_id, user_id=envelope.recipient_id).first()


def eligible(envelope):
    from apps.accounts.staff_identity import is_person
    from apps.makerspaces.servability import is_servable

    row = _row(envelope) if envelope.event in {EVENT, "staff_role_changed"} else None
    from apps.accounts.staff_account_policy import role_keys
    from apps.machines.member_scope_services import current_scope, current_machine_scope
    scopes_match = (envelope.context.get("machine_type_ids", current_scope(row)) == current_scope(row)
        and envelope.context.get("machine_ids", current_machine_scope(row)) == current_machine_scope(row)) if row else False
    return bool(row is not None and row.status == "active" and row.receives_notifications and is_servable(row.makerspace)
                and is_person(row.user) and row.user.is_active and row.user.access_status == "active"
                and not row.user.is_tenant_dump_stub
                and envelope.context.get("roles") == sorted(role_keys(row)) and scopes_match
                and envelope.revision == revision_for(row))


def revision_for(row):
    from django.db.models import Q
    from apps.accounts.staff_account_policy import role_keys
    from apps.audit.models import AuditLog
    # Final caller audits may follow this hook. Bind the role snapshot to receipts
    # already persisted by lifecycle, scope and loss writers before this notice.
    latest = AuditLog.objects.filter(Q(target_type="accounts.user", target_id=str(row.user_id))
        | Q(target_type="makerspaces.makerspacemembership", target_id=str(row.pk)), makerspace_id=row.makerspace_id,
        action__in=("staff_role.restored", "staff_role.granted", "staff_role.invitation_accepted",
                    "staff.machine_scope_changed", "account.authority_notice_queued")).order_by("-pk").first()
    revision = str(latest.event_uuid) if latest else str(row.activated_at or "1")
    return hashlib.sha256((revision + ":" + ",".join(sorted(role_keys(row)))).encode()).hexdigest()


def _emit(row, event=EVENT):
    from django.utils.translation import gettext
    from apps.accounts.staff_account_policy import role_keys
    from apps.integrations.notification_outbox import emit
    from apps.makerspaces.models import MakerspaceRole
    from apps.machines.member_scope_services import current_scope, current_machine_scope

    names = dict(MakerspaceRole.objects.filter(makerspace_id=row.makerspace_id).values_list("slug", "name"))
    roles = ", ".join(names.get(slug, slug) for slug in role_keys(row))
    space = row.makerspace
    revision = revision_for(row)
    with transaction.atomic():
        emit(makerspace=space, recipient=row.user, feature="api_access", stream="accounts", event=event,
             audience="member", source_kind=SOURCE, source_id=str(row.pk), revision=revision,
             dedup_key=f"staff-role:{row.pk}:{revision}:{row.status}:{event}",
             context={"membership_id": row.pk, "roles": sorted(role_keys(row)),
                      "machine_type_ids": current_scope(row), "machine_ids": current_machine_scope(row)},
             rendered=lambda: {
                 "subject": gettext("You have a staff role at %(space)s") % {"space": space.name},
                 "text": gettext("You were given the %(roles)s role at %(space)s. Open the staff "
                                 "console from your account. Staff screens need two-step sign-in: "
                                 "set it up within three days.") % {"roles": roles, "space": space.name}})



@deferred_fanout()
def notify_granted(row, *, event=EVENT):
    """Persist in the grant transaction; delivery runs after commit."""
    from apps.makerspaces.models import MakerspaceMembership

    def _send():
        fresh = MakerspaceMembership.staff_tracks.select_related("user", "makerspace").filter(pk=row.pk).first()
        if fresh is not None and fresh.status == "active":
            _emit(fresh, event)

    _send()


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    from apps.integrations.notification_catalog_authority import render
    register_source(SOURCE, NotificationSource(eligible, render))
