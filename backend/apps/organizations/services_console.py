"""Superadmin organization setup, with tenant roots locked before changing reach."""
from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException, PermissionDenied

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.admin_api.permissions import active_user
from apps.audit import services as audit
from apps.makerspaces.servability import servable_queryset
from apps.organizations.access import is_superadmin
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.tenant_migration.gate_runtime import assert_write_allowed


class OrganizationConflict(APIException):
    status_code = 409
    default_code = "organization_conflict"
    default_detail = "The organization or owner relationship changed. Refresh and try again."

    def __init__(self, detail=None):
        super().__init__({"detail": detail or self.default_detail, "code": self.default_code})


def require_superadmin(actor):
    if not active_user(actor) or not is_superadmin(actor):
        raise PermissionDenied()


def visible_spaces(actor):
    return rbac.scope_by_action(actor, rbac.Action.MANAGE_MAKERSPACE,
                                servable_queryset(), field="pk")


@transaction.atomic
def create_organization(actor, **values):
    require_superadmin(actor)
    from apps.organizations.services_review import assert_slug_available

    try:
        with transaction.atomic():
            if values.get("slug"):
                assert_slug_available(values["slug"], actor=actor)
            row = Organization.objects.create(created_by=actor, **values)
    except IntegrityError as exc:
        raise OrganizationConflict(gettext("An organization with this slug already exists.")) from exc
    audit.record(actor, "organization.created", target=row, meta={"fields": sorted(values)})
    return row


@transaction.atomic
def change_link(actor, organization_id, makerspace_id, *, relationship=None):
    require_superadmin(actor)
    # Resolve visibility before returning a gate error for an unservable tenant. Take
    # the shared freeze lock before the makerspace root lock, as other services do.
    get_object_or_404(visible_spaces(actor), pk=makerspace_id)
    assert_write_allowed(makerspace_id)
    from apps.card_designs.org_default_locks import lock_for_link_change
    lock_for_link_change(organization_id, makerspace_id, owned=relationship == "owner")
    space = get_object_or_404(lock_makerspace_rows((makerspace_id,), role="write", rows=visible_spaces(actor)))
    organization = get_object_or_404(Organization.objects.select_for_update(), pk=organization_id)
    links = OrganizationMakerspace.objects.filter(organization=organization, makerspace=space)
    if relationship is None:
        row = get_object_or_404(links)
        audit.record(actor, "organization.link_deleted", makerspace=space, target=row,
                     meta={"organization_id": organization.pk, "relationship": row.relationship})
        row.delete()
        _rehome_default_card(actor, organization.pk)
        return None
    if not organization.is_active:
        raise OrganizationConflict(gettext("Reactivate the organization before linking a makerspace."))
    if organization.review_status != "approved":
        raise OrganizationConflict(gettext("This organization is not approved yet."))
    if relationship not in OrganizationMakerspace.Relationship.values:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"relationship": gettext("Unknown relationship.")})
    if not links.exists():  # a NEW link only; changing the relationship of an existing one adds nothing
        from apps.managed_hosting.extra_quotas import check_extra_quota
        check_extra_quota(space, "organizations_linked")  # decision 284: typed 409
    try:
        with transaction.atomic():
            row, created = links.get_or_create(
                organization=organization, makerspace=space,
                defaults={"relationship": relationship, "created_by": actor},
            )
            changed = not created and row.relationship != relationship
            if changed:
                row.relationship = relationship
                row.save(update_fields=["relationship", "updated_at"])
    except IntegrityError as exc:
        raise OrganizationConflict(gettext("This makerspace already has an owner organization.")) from exc
    if created or changed:
        audit.record(actor, "organization.link_created" if created else "organization.link_updated",
                     makerspace=space, target=row,
                     meta={"organization_id": organization.pk, "relationship": relationship})
        _rehome_default_card(actor, organization.pk)
    return row


def _rehome_default_card(actor, organization_id):
    """The default member card follows the first space the organisation owns (decision 2285)."""
    from apps.card_designs.org_default_home import rehome
    rehome(actor, organization_id)
