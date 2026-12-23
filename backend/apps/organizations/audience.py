"""Account eligibility for explicit organizations; no domain or RBAC dependency."""

from contextlib import nullcontext

from django.db.models import Exists, OuterRef, Q

from apps.accounts.staff_identity import person_q
from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.servability import servable_q
from apps.tenant_rls.context import bind, current, tenant_context
from .models import Organization, OrganizationMakerspace, OrganizationMembership


def usable_spaces():
    return Makerspace.objects.filter(servable_q())


def active_accounts(queryset=None):
    return (queryset if queryset is not None else User.objects.all()).filter(person_q(),
        is_active=True, access_status="active", is_tenant_dump_stub=False,
    )


def eligible_accounts(organization_ids, queryset=None):
    """Batch SQL predicate, independent of action grants and profile publication.

    Inside a request bound to one space the links and memberships of the organization's other
    spaces are invisible, so the answer is computed under exactly those spaces and returned as ids.
    """
    scope = _sibling_scope(organization_ids)
    if scope:
        with tenant_context(scope, label="organizations.audience"):
            ids = list(_eligible(organization_ids, queryset).values_list("pk", flat=True))
        return (queryset if queryset is not None else User.objects.all()).filter(pk__in=ids)
    return _eligible(organization_ids, queryset)


def _sibling_scope(organization_ids):
    """The bound spaces plus the organizations' owned ones, or None when nothing is hidden."""
    binding = current()
    if binding is None or binding.capability:
        return None
    owned = owned_space_ids(organization_ids)
    return None if owned <= binding.scope else binding.scope | owned


def sibling_binding(organization_ids):
    """Let a source lock reach the membership rows it names in the organizations' other spaces."""
    scope = _sibling_scope(organization_ids)
    return tenant_context(scope, label="organizations.audience") if scope else nullcontext()


def _eligible(organization_ids, queryset):
    organizations = Organization.objects.filter(
        pk__in=organization_ids, is_active=True, review_status="approved")
    direct = OrganizationMembership.objects.filter(
        organization_id__in=organizations.values("pk"), user_id=OuterRef("pk"), status="active",
    )
    owned_spaces = OrganizationMakerspace.objects.filter(
        organization_id__in=organizations.values("pk"), relationship="owner",
        makerspace_id__in=usable_spaces().values("pk"),
    )
    local = MakerspaceMembership.objects.filter(
        user_id=OuterRef("pk"), status="active",
        makerspace_id__in=owned_spaces.values("makerspace_id"),
    )
    return active_accounts(queryset).alias(
        audience_direct=Exists(direct), audience_local=Exists(local),
    ).filter(Q(audience_direct=True) | Q(audience_local=True))


def owned_space_ids(organization_ids):
    # Include unavailable rows in the fence: reactivation must also serialize.
    # Only the ids are read outside the tenant binding, which hides links of other spaces.
    with bind(None):
        return set(OrganizationMakerspace.objects.filter(
            organization_id__in=organization_ids, relationship="owner",
        ).values_list("makerspace_id", flat=True))


def lock_membership_sources(organization_ids, user_ids, space_ids):
    """Caller holds sorted space locks. Parents -> accounts -> links -> memberships.

    UPDATE/DELETE on these exact rows must wait, including the Django admin paths.
    NO KEY UPDATE accounts allow concurrent foreign-key inserts, preventing reciprocal
    registrations from deadlocking on otherwise unrelated account identities.
    """
    with sibling_binding(organization_ids):
        _lock_sources(organization_ids, user_ids, space_ids)


def _lock_sources(organization_ids, user_ids, space_ids):
    list(Organization.objects.select_for_update().filter(pk__in=organization_ids).order_by("pk"))
    list(User.objects.select_for_update(no_key=True).filter(pk__in=user_ids).order_by("pk"))
    list(OrganizationMakerspace.objects.select_for_update().filter(
        makerspace_id__in=space_ids,
    ).order_by("pk"))
    list(OrganizationMembership.objects.select_for_update().filter(
        organization_id__in=organization_ids, user_id__in=user_ids,
    ).order_by("pk"))
    list(MakerspaceMembership.objects.select_for_update().filter(
        makerspace_id__in=space_ids, user_id__in=user_ids,
    ).order_by("pk"))
