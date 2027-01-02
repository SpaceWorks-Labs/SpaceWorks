"""Optional operational summaries use today's managers, never the revoked role."""
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.core.lock_order import enter_pii_fence, lock_makerspaces
from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.servability import request_scope, servable_queryset
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource

SOURCE = "accounts.authority_summary"


def managers(space):
    rows = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.select_related("user"), makerspace_id=space.pk)
    return [row.user for row in rows.filter(status="active", receives_notifications=True,
        assigned_role__slug="space_manager", user__is_active=True, user__access_status="active")
        if rbac.can(row.user, rbac.Action.MANAGE_MAKERSPACE, space.pk)]


def affected_spaces(receipt):
    if receipt.makerspace_id:
        return {receipt.makerspace_id}
    from apps.organizations.models import OrganizationMakerspace
    if receipt.meta.get("event") == "authority_changed" and receipt.meta.get("organization_id"):
        return set(OrganizationMakerspace.objects.filter(organization_id=receipt.meta["organization_id"])
                   .values_list("makerspace_id", flat=True))
    return access_tenant_ids(receipt.meta["recipient_id"])


def access_tenant_ids(user_id):
    from apps.organizations.models import OrganizationMakerspace

    # Global access changes affect retained local rows and live organization grants.
    ids = set(MakerspaceMembership.all_tracks.filter(user_id=user_id).values_list("makerspace_id", flat=True))
    ids.update(OrganizationMakerspace.objects.filter(organization__memberships__user_id=user_id)
               .values_list("makerspace_id", flat=True))
    return ids


@transaction.atomic
def enqueue(receipt, space=None):
    if space is None:
        from apps.tenant_rls.context import capability_context
        with capability_context("notification_fanout", label="global-authority-summaries"):
            with request_scope():
                spaces = list(servable_queryset().filter(pk__in=affected_spaces(receipt)).order_by("pk"))
            ids = {current.pk for current in spaces}
            if ids:
                enter_pii_fence(ids)
                lock_makerspaces(ids, role="write", for_pii=True)
            for current in spaces:
                enqueue(receipt, current)
        return
    for user in managers(space):
        emit(makerspace=space, recipient=user, feature="api_access", stream="accounts",
            event=receipt.meta["event"], audience="staff", source_kind=SOURCE, source_id=str(receipt.pk),
            revision=str(receipt.event_uuid), dedup_key=f"authority-summary:{receipt.pk}:{space.pk}:{user.pk}",
            context={}, rendered=lambda: {"subject": gettext("Staff authority changed"),
                "text": gettext("Sign in to review the staff authority change history."),
                "link": f"/m/{space.slug}/admin/staff"})


@transaction.atomic
def account_secured(user):
    """Tell the managers of every space ``user`` has authority in that the account was secured: what it did there
    lately may not have been its owner's doing."""
    from apps.audit import services as audit
    from apps.organizations.models import OrganizationMakerspace, OrganizationMembership
    from apps.tenant_rls.context import capability_context

    with capability_context("notification_fanout", label="global-authority-summaries"):
        ids = set(MakerspaceMembership.staff_tracks.filter(user=user, status="active")
                  .values_list("makerspace_id", flat=True))
        ids |= set(OrganizationMakerspace.objects.filter(organization__in=OrganizationMembership.objects.filter(
            ~Q(granted_actions=[]) | ~Q(governance_actions=[]), user=user, status="active",
        ).values("organization")).values_list("makerspace_id", flat=True))
        with request_scope():
            spaces = list(servable_queryset().filter(pk__in=ids).order_by("pk"))
        if spaces:
            enter_pii_fence({space.pk for space in spaces})
            lock_makerspaces({space.pk for space in spaces}, role="write", for_pii=True)
        for space in spaces:
            enqueue(audit.record(user, "account.authority_notice_queued", makerspace=space, target=user, meta={
                "event": "authority_changed", "recipient_id": user.pk, "subject_id": str(user.pk),
                "revision": "", "organization_id": None}), space)


def eligible(envelope):
    receipt = AuditLog.objects.filter(pk=envelope.source_id, action="account.authority_notice_queued").first()
    return bool(receipt and envelope.makerspace_id in affected_spaces(receipt)
        and str(receipt.event_uuid) == envelope.revision
        and envelope.recipient_id in {user.pk for user in managers(envelope.makerspace)})


from apps.integrations.notification_catalog_authority import render
NOTICE_SOURCE = NotificationSource(eligible, render)
