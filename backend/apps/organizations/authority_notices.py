"""Global organization authority receipts, including direct /control/ writers.

Signals cover save/delete entrypoints; they observe authority, and never decide it.
Organization governance stays global and never manufactures a local staff identity.
"""
from django.db import transaction
from django.db.models.signals import pre_save, post_save, pre_delete, post_delete
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.integrations.platform_mail_intents import queue
from . import governance
from .models import Organization, OrganizationMembership, OrganizationMakerspace

SOURCE = "organization.authority_operational"
ACTION = "organization.authority_notice_queued"


def authority(row):
    if row is None or row.status != "active" or not row.organization.is_active:
        return set()
    # Namespace the two action sets: equal strings must not hide a loss.
    return ({"governance:" + key for key in set(row.governance_actions or []) & governance.GOVERNANCE_ACTIONS}
            | {"tenant:" + key for key in set(row.granted_actions or []) & rbac.ORGANIZATION_GRANTABLE_ACTIONS})


def governors(organization, memberships=None):
    from apps.accounts.native_session import is_native_session
    from .access import is_superadmin
    from .services_governance import live_governors

    if memberships is None:
        memberships = list(organization.memberships.select_related("user").filter(status="active"))
    active = [row for row in memberships if row.status == "active" and not is_native_session(row.user)]
    allowed = {row.user_id for row in live_governors(active)} if organization.is_active else set()
    return [row.user for row in active if row.user_id in allowed or is_superadmin(row.user)]


def optional(receipt, user, *, summary=False):
    from apps.accounts.platform_notice_preferences import enabled
    event = "authority_summary" if summary else "authority_granted"
    if not enabled(user, "organization." + event):
        return
    queue(receipt, user, source_kind=SOURCE, stream="organization", event=event)


@transaction.atomic
def changed(row, before, after, *, space=None, summary_users=None):
    if before == after:
        return
    loss = bool(before - after)
    if loss:
        from apps.accounts.authority_notices import record
        record(None, row.user, "authority_changed", subject=row, revision=row.updated_at,
               organization_id=row.organization_id, makerspace=space)
    receipt = audit.record(None, ACTION, target=row.user, makerspace=space,
        meta={"organization_id": row.organization_id, "affected_id": row.user_id,
              "membership_id": row.pk, "loss": loss, "revision": str(row.updated_at)})
    if after - before:
        optional(receipt, row.user)
    if summary_users is None:
        summary_users = governors(row.organization)
    for user in summary_users:
        if user.pk != row.user_id:
            optional(receipt, user, summary=True)


def before_membership(sender, instance, raw=False, **kwargs):
    if raw:
        return
    old = sender.objects.select_for_update().select_related("organization").filter(pk=instance.pk).first() if instance.pk else None
    instance._notice_authority_before = authority(old)


def after_membership(sender, instance, raw=False, **kwargs):
    if raw or "_notice_authority_before" not in instance.__dict__:
        return
    current = sender.objects.select_related("organization").get(pk=instance.pk)
    changed(current, instance.__dict__.pop("_notice_authority_before"), authority(current))


def deleting_membership(sender, instance, **kwargs):
    instance._notice_authority_before = authority(instance)


def deleted_membership(sender, instance, **kwargs):
    changed(instance, instance.__dict__.pop("_notice_authority_before", set()), set())


def before_organization(sender, instance, raw=False, **kwargs):
    if raw or not instance.pk:
        return
    old = sender.objects.select_for_update().filter(pk=instance.pk).first()
    instance._notice_org_before = old.is_active if old else instance.is_active


def after_organization(sender, instance, raw=False, **kwargs):
    before = instance.__dict__.pop("_notice_org_before", instance.is_active)
    instance.is_active = sender.objects.values_list("is_active", flat=True).get(pk=instance.pk)
    if raw or before == instance.is_active:
        return
    members = list(instance.memberships.select_related("user", "organization"))
    summary_users = governors(instance, members)
    for row in members:
        # The resolver gates on is_active; review publication alone grants no RBAC.
        actions = ({"governance:" + key for key in set(row.governance_actions or []) & governance.GOVERNANCE_ACTIONS}
                   | {"tenant:" + key for key in set(row.granted_actions or []) & rbac.ORGANIZATION_GRANTABLE_ACTIONS})
        if row.status == "active":
            changed(row, actions if before else set(), actions if instance.is_active else set(), summary_users=summary_users)


def link_changed(sender, instance, created=False, **kwargs):
    if kwargs.get("raw") or not created:
        return
    link_notice(instance, loss=False)


def link_deleted(sender, instance, **kwargs):
    link_notice(instance, loss=True)


def link_notice(link, *, loss):
    members = list(link.organization.memberships.select_related("user", "organization").filter(status="active"))
    summary_users = governors(link.organization, members)
    for row in members:
        actions = {"tenant:" + key for key in set(row.granted_actions or []) & rbac.ORGANIZATION_GRANTABLE_ACTIONS}
        if actions and link.organization.is_active:
            changed(row, actions if loss else set(), set() if loss else actions,
                    space=link.makerspace, summary_users=summary_users)


def access_changed(user, receipt):
    for row in OrganizationMembership.objects.select_related("organization").filter(user=user, status="active"):
        summary = audit.record(None, ACTION, target=user, meta={"organization_id": row.organization_id,
            "affected_id": user.pk, "membership_id": row.pk, "loss": receipt.meta["event"] == "access_restricted",
            "revision": str(receipt.event_uuid)})
        for governor in governors(row.organization):
            if governor.pk != user.pk:
                optional(summary, governor, summary=True)


def prepare(log):
    receipt = AuditLog.objects.filter(pk=log.source_id, action=ACTION).first()
    if receipt is None or log.event not in {"authority_granted", "authority_summary"}:
        return False
    org = Organization.objects.filter(pk=receipt.meta["organization_id"], is_active=True).first()
    user = User.objects.filter(pk=log.recipient_id, is_active=True, access_status="active",
        email_verified_at__isnull=False, retired_at__isnull=True, merged_into__isnull=True,
        is_tenant_dump_stub=False).first()
    if org is None or user is None or not user.email:
        return False
    from apps.accounts.platform_notice_preferences import enabled
    if not enabled(user, "organization." + log.event):
        return False
    if log.event == "authority_summary":
        if user.pk == receipt.meta["affected_id"] or user.pk not in {u.pk for u in governors(org)}:
            return False
    else:
        row = org.memberships.filter(pk=receipt.meta["membership_id"], user=user).first()
        latest = AuditLog.objects.filter(action=ACTION, meta__membership_id=receipt.meta["membership_id"]).order_by("-pk").first()
        if (user.pk != receipt.meta["affected_id"] or not authority(row)
                or str(row.updated_at) != receipt.meta["revision"] or latest.pk != receipt.pk):
            return False
    from apps.integrations.delivery_content import render
    from config.locale_resolution import override_for
    with override_for(user=user):
        render(log, to_email=user.email, subject=gettext("Organization authority changed"),
               text_body=gettext("Sign in to review your organization's authority change history."))
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_mail
    register_mail(SOURCE, DeliverySource(prepare, digestible=False))
    handlers = [(pre_save, OrganizationMembership, before_membership),
                (post_save, OrganizationMembership, after_membership),
                (pre_delete, OrganizationMembership, deleting_membership),
                (post_delete, OrganizationMembership, deleted_membership),
                (pre_save, Organization, before_organization), (post_save, Organization, after_organization),
                (post_save, OrganizationMakerspace, link_changed), (post_delete, OrganizationMakerspace, link_deleted)]
    for signal, model, handler in handlers:
        signal.connect(handler, sender=model, weak=False, dispatch_uid="org.authority." + handler.__name__)
