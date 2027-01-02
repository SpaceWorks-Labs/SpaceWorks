"""D07 inventory lanes A and E, part 10 (CEN-AE): builders made by the real writers for consents, lost-found claims and quiz versions.
Importing this module never touches the database.

* membership consents: the `membership.consent` feature on, a published purpose and notice version (settings row), and the census member's
  own consent given through `membership_consent.give` (the list needs a non-empty ledger, the withdraw needs a live consent);
* lost-found claim decline: a found item with a pending claim from the census member (`lost_found_services.request_claim`);
* quiz version diff: the immutable `FormVersion` row of the census quiz's current revision (`services_quiz.create_quiz` writes it; the
  generic census row is built without one), and the `from`/`to` query the shared factory does not know (`inv_lane_e_09_D07.QUERIES`).
"""
CONSENT_ROUTES = frozenset({"member-membership-consents"})
PURPOSE = "d07-research"


def _short(operation):
    return operation.name.split(":")[-1]


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def consent_state(operation, world):
    if _short(operation) not in CONSENT_ROUTES:
        return {}
    from apps.makerspaces import membership_consent
    from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceMembershipSettings
    from tests.census.inv_lane_e_05_D07 import _switch
    _switch(world, modules=("membership",), features=("membership.consent",))
    membership = world.objects.get("makerspaces.MakerspaceMembership:community") or MakerspaceMembership.objects.get(
        makerspace=world.space, user=world.actor)
    with _write(world):
        space = Makerspace.objects.get(pk=world.space.pk)
        settings, _ = MakerspaceMembershipSettings.objects.get_or_create(makerspace=space)
        MakerspaceMembershipSettings.objects.filter(pk=settings.pk).update(
            consent_purposes=membership_consent.validate_purposes([{"key": PURPOSE, "label": "D07 research"}]),
            privacy_notice_version="d07-v1")
        membership_consent.give(world.actor, membership, PURPOSE)
    return {}


def claim_request(operation, world):
    if _short(operation) != "admin-lost-found-claim-decline":
        return {}
    from apps.makerspaces import lost_found_services
    from apps.makerspaces.models import LostFoundItem, Makerspace
    from tests.census.adapters.d07_models import local_row
    from tests.census.inv_lane_e_05_D07 import _switch
    _switch(world, modules=("membership",), features=("membership.lost_found",))
    item = local_row(LostFoundItem, world)
    _activate_member(world)  # only an active member may claim
    with _write(world):
        space = Makerspace.objects.get(pk=world.space.pk)
        LostFoundItem.objects.filter(pk=item.pk).update(status=LostFoundItem.Status.FOUND, claim_requested_by=None)
        lost_found_services.request_claim(world.actor, space, item.pk)
    return {}


def quiz_version(operation, world):
    if operation.bare_name != "admin-quiz-version-diff":
        return {}
    from apps.forms_quiz.models import FormVersion, Quiz
    from tests.census.adapters.d07_models import local_row
    quiz = local_row(Quiz, world)
    with _write(world):
        FormVersion.objects.get_or_create(makerspace_id=world.space.pk, form_key=quiz.form_key, revision=quiz.revision,
                                          defaults={"schema": quiz.schema, "created_by": world.actor})
    return {}


COMMUNITY_ROUTES = frozenset({"equipment-kit-public-detail", "equipment-kit-public-list", "public-inventory-watch"})


def community_member(operation, world):
    """These public routes answer only an active COMMUNITY member (`require_active_member`): the same real activation lane E uses
    (`membership_activation._activate_membership`), keyed in the world as `d07_model_rules.holder_membership` reads it."""
    if _short(operation) not in COMMUNITY_ROUTES:
        return {}
    _activate_member(world)
    return {}


def _activate_member(world):
    from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
    if not MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor, status="active").exists():
        from apps.makerspaces.membership_activation import _activate_membership
        role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
        with _write(world):
            _activate_membership(world.actor, world.space, world.actor, role, source="manual")
    world.objects["makerspaces.MakerspaceMembership:community"] = MakerspaceMembership.objects.get(
        makerspace=world.space, user=world.actor)


def watchable_product(operation, world):
    """`notify_me.subscribe` admits only a PUBLIC, non-archived, OUT-OF-STOCK product whose availability is public, in a space with
    public inventory and the `inventory.notify_when_back` feature on."""
    if operation.bare_name != "public-inventory-watch":
        return {}
    from apps.inventory.models import InventoryProduct
    from tests.census.adapters.d07_models import local_row
    from tests.census.inv_lane_e_05_D07 import _switch
    product = local_row(InventoryProduct, world)
    _switch(world, modules=("public_inventory",), features=("inventory.notify_when_back",), public_inventory_enabled=True)
    with _write(world):
        InventoryProduct.objects.filter(pk=product.pk).update(
            is_public=True, is_archived=False, available_quantity=0, public_availability_mode="status_only")
    return {"pk": product.pk}


def public_catalogue(operation, world):
    """Categories list only categories holding a PUBLIC product; the stats page needs the public site and stats switches plus a section."""
    if operation.bare_name not in {"public-inventory-categories", "public-makerspace-stats"}:
        return {}
    from apps.inventory.models import Category, InventoryProduct
    from tests.census.adapters.d07_models import local_row
    from tests.census.inv_lane_e_05_D07 import _switch
    product, category = local_row(InventoryProduct, world), local_row(Category, world)
    _switch(world, modules=("public_inventory",), public_inventory_enabled=True, public_stats_enabled=True, public_site_enabled=True)
    with _write(world):
        InventoryProduct.objects.filter(pk=product.pk).update(is_public=True, is_archived=False, category=category)
    return {}


def verified_email(operation, world):
    """`request_membership` needs an ACTIVE account with a VERIFIED email: the census actor's address is verified (as the account claim does)."""
    if _short(operation) != "public-membership-request":
        return {}
    from django.utils import timezone
    from apps.accounts.models import User
    User.objects.filter(pk=world.actor.pk, email_verified_at__isnull=True).update(email_verified_at=timezone.now())
    world.actor.refresh_from_db()
    return {}


def facts(operation, world):
    if _short(operation) in CONSENT_ROUTES and operation.method in {"POST", "DELETE"}:
        return {"purpose": PURPOSE}  # the purpose the settings row publishes (`consent_state`), not a sampled string
    if operation.bare_name == "admin-card-number-scheme-title" and operation.method == "PUT":
        return {"pattern": "D07-{SEQ:4}"}  # the sampled string has no {SEQ}: the smallest pattern the validator accepts
    return {}


BUILDERS = [consent_state, claim_request, quiz_version, community_member, watchable_product, public_catalogue, verified_email]
FACTS = [facts]
