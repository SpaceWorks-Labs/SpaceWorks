"""One organisation default member-card design across every space the organisation owns (O-B4, parity C21).

There is ONE member card per member (a member of an organisation's home space holds a single card that is
both the space's and the organisation's membership card); this is only the DEFAULT DESIGN of those cards.
The design row is anchored on an owned space that is in use (`organization` set, no plan or title);
resolution lets every owned space fall back to it before its own space default.

Only owned spaces in use count (decision 2302): editing needs `MANAGE_MEMBER_CARDS` in EVERY one of them: the actor's scope must cover all of them
(`scope_by_action`, count equality), so an organisation default can never be changed by someone who could
not change the card in one of the spaces it reaches. Anyone else gets the uniform 404.
"""
from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit

from .models import CardDesign


def owned_space_ids(organization_id):
    """EVERY owned space, in order: a request bound to one of them would only see its own link."""
    from apps.organizations.models import OrganizationMakerspace
    from apps.tenant_rls.context import bind
    with bind(None):
        return list(OrganizationMakerspace.objects.filter(organization_id=organization_id, relationship="owner")
                    .order_by("makerspace_id").values_list("makerspace_id", flat=True))


def is_in_use(space):
    """Not archived, moved away, paused or otherwise out of service. The same answer for every actor."""
    return space.archived_at is None and space.lifecycle_state == space.LifecycleState.ACTIVE


def in_use_space_ids(organization_id):
    from apps.makerspaces.models import Makerspace
    from apps.tenant_rls.context import bind
    ids = owned_space_ids(organization_id)
    with bind(None):
        spaces = Makerspace.objects.in_bulk(ids)
    return [i for i in ids if i in spaces and is_in_use(spaces[i])]


def owner_organization_id(makerspace_id):
    from apps.organizations.models import OrganizationMakerspace
    return OrganizationMakerspace.objects.filter(makerspace_id=makerspace_id, relationship="owner").values_list(
        "organization_id", flat=True).first()


def paused(organization_id):
    """Suspended by the platform (or switched off): its shared design is not printed."""
    from apps.organizations.models import Organization
    return Organization.objects.filter(Q(is_active=False) | Q(review_status="suspended"), pk=organization_id).exists()


def unprinted_shared_design_organization(design):
    """The paused organisation whose shared design this design's staff should be told about: the shared
    design itself, or a member-card design of a space whose owner has a published default."""
    from apps.tenant_rls.context import bind
    if design.domain != CardDesign.Domain.MEMBER_CARDS:
        return None
    organization_id = design.organization_id or owner_organization_id(design.makerspace_id)
    if not organization_id or not paused(organization_id):
        return None
    if design.organization_id:
        return organization_id
    with bind(None):
        published = CardDesign.objects.filter(organization_id=organization_id, domain=design.domain,
                                              event__isnull=True, archived_at__isnull=True,
                                              published_at__isnull=False).exists()
    return organization_id if published else None


def can_manage(actor, organization_id):
    """MANAGE_MEMBER_CARDS in every owned space (and at least one is owned)."""
    return holds_everywhere(actor, organization_id, rbac.Action.MANAGE_MEMBER_CARDS)


def holds_everywhere(actor, organization_id, action):
    """``action`` in every owned space that is in use (and at least one is)."""
    from apps.makerspaces.models import Makerspace
    from apps.tenant_rls.context import reach_context
    ids = in_use_space_ids(organization_id)
    if not ids:
        return False
    # The actor's roles in the other owned spaces are invisible from a request bound to one of them.
    with reach_context(ids, label="card_designs.org_default"):
        reachable = rbac.scope_by_action(actor, action, Makerspace.objects.filter(pk__in=ids), field="id").count()
    return reachable == len(ids)


def organization_for(actor, organization_id):
    from apps.organizations.models import Organization
    org = Organization.objects.filter(pk=organization_id).first()
    if org is None:
        raise NotFound()
    if not can_manage(actor, organization_id):
        # 593: staff standing in an owned space without manage_member_cards is 403; no standing stays 404.
        from apps.accounts.tenant_refusal import has_staff_standing
        owned = owned_space_ids(organization_id)
        # Decision 1069: only a role holding NO manage_member_cards in any owned space is told 403; partial reach is 404.
        if any(has_staff_standing(actor, space_id) for space_id in owned) and not any(
                rbac.can(actor, rbac.Action.MANAGE_MEMBER_CARDS, space_id) for space_id in owned):
            raise PermissionDenied()
        raise NotFound()
    return org


def require_default_surface(space):
    from .switches import domain_on
    if not domain_on(space, "member_cards"):
        raise NotFound()


def require_default_anchor(organization_id):
    from apps.makerspaces.models import Makerspace
    ids = in_use_space_ids(organization_id)
    anchor = Makerspace.objects.filter(pk=ids[0]).first() if ids else None
    if anchor is None:
        raise NotFound()
    require_default_surface(anchor)


def existing(organization_id):
    return CardDesign.objects.filter(organization_id=organization_id, domain="member_cards",
                                     event__isnull=True).first()


@transaction.atomic
def create(actor, organization, *, template=None, theme="light", revalidate_access=False):
    """-> (design, created). Seeds from a shipped template; one default per organisation."""
    from .resolution import get_or_create
    ids = in_use_space_ids(organization.pk)
    if not ids:
        raise ValidationError({"detail": gettext("This organisation owns no makerspace.")})
    from apps.makerspaces.models import Makerspace
    if revalidate_access:
        from apps.core.lock_order import lock_makerspace
        from apps.organizations.models import Organization
        # Owner-link changes take the space root before the organization lock.
        anchor = lock_makerspace(ids[0], role="write")
        organization = Organization.objects.select_for_update().filter(pk=organization.pk).first()
        if organization is None:
            raise NotFound()
        current_ids = in_use_space_ids(organization.pk)
        if not current_ids or current_ids[0] != anchor.pk:
            raise NotFound()
        organization_for(actor, organization.pk)
        require_default_surface(anchor)
        ids = current_ids
    else:
        anchor = Makerspace.objects.get(pk=ids[0])
    from .whole_space import require_whole_spaces
    require_whole_spaces(actor, ids)  # it prints in every one of them (decision 2304)
    if existing(organization.pk) is not None:  # one per organisation, wherever its row is now
        from .org_default_home import rehome
        anchor = rehome(actor, organization.pk).makerspace
    row, created = get_or_create(anchor, "member_cards", actor=actor, template=template, theme=theme,
                                 organization=organization)
    if created:
        audit.record(actor, "card_design.org_default_created", makerspace=anchor, target=row,
                     meta={"design_id": row.pk, "organization_id": organization.pk, "spaces": len(ids)})
    return row, created
