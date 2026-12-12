"""Tenant-owned invoice recipients; every contact retains live finance authority."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.makerspaces.models import MakerspaceMembership
from apps.tenant_migration.gate_runtime import tenant_write
from .models import HostingInvoice


def authorized(user, space_id):
    return bool(user.is_active and user.access_status == "active" and not user.is_tenant_dump_stub
        and user.retired_at is None and user.merged_into_id is None
        and (rbac.can(user, rbac.Action.MANAGE_MAKERSPACE, space_id)
             or rbac.can(user, rbac.Action.VIEW_FINANCE, space_id)))


def choices(space_id):
    from apps.organizations.models import OrganizationMembership
    rows = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(), makerspace_id=space_id)
    ids = set(rows.filter(status="active").values_list("user_id", flat=True))
    ids.update(OrganizationMembership.objects.filter(status="active", organization__is_active=True,
        organization__makerspace_links__makerspace_id=space_id).values_list("user_id", flat=True))
    return [{"id": user.pk, "name": user.display_name or user.get_full_name() or user.username}
            for user in User.objects.filter(pk__in=ids).order_by("pk") if authorized(user, space_id)]


def validate(space_id, ids):
    if (not isinstance(ids, list) or len(ids) > 50 or any(type(pk) is not int or pk < 1 for pk in ids)
            or len(ids) != len(set(ids))):
        raise ValidationError({"billing_contact_ids": gettext("Choose distinct authorized billing contacts for this space.")})
    users = list(User.objects.filter(pk__in=ids))
    if len(users) != len(ids) or any(not authorized(user, space_id) for user in users):
        raise ValidationError({"billing_contact_ids": gettext("Choose authorized billing contacts for this space.")})
    return sorted(ids)


def replace(space, invoice_id, ids, *, actor):
    with tenant_write(space.pk), transaction.atomic():
        from apps.makerspaces.models import Makerspace
        Makerspace.objects.select_for_update(no_key=True).get(pk=space.pk)
        actor = User.objects.get(pk=actor.pk)
        # Recheck under the write transaction; the HTTP admission alone is not a grant.
        if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, space.pk):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied()
        row = get_object_or_404(HostingInvoice.objects.select_for_update(), pk=invoice_id, makerspace=space)
        values = validate(space.pk, ids)
        if row.billing_contact_ids != values:
            row.billing_contact_ids = values
            row.save(update_fields=["billing_contact_ids"])
            audit.record(actor, "managed_hosting.billing_contacts_updated", makerspace=space, target=row,
                         meta={"contact_ids": values})
        return row
