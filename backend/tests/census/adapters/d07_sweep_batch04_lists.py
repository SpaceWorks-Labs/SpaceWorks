"""Retained tenant rows for D07 list controls and their scoped projections."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4


SHORTAGES = "admin-consumable-planned-shortages"
CONSUMABLES = "admin-consumables"
DONATIONS = {"admin-donation-campaigns", "admin-donation-donors", "admin-donation-pledges"}
LISTS = DONATIONS | {SHORTAGES, CONSUMABLES, "admin-chat-templates", "admin-day-pass-products"}
CASES = frozenset((name, "GET") for name in LISTS)


def inventory_rows(world, name):
    # 1290 sweep: seed count stock and a linked live plan whose planned use exceeds available stock; backend/apps/inventory/consumables.py:40-48 and backend/apps/operations/consumable_shortages.py:39-58,70-85
    from django.db import transaction
    from django.utils import timezone
    from apps.bookings import services
    from apps.inventory import equipment_kit_services as kits
    from apps.inventory.equipment_plan_service import create_plan_locked
    from apps.makerspaces.models import Makerspace
    from apps.separability.equipment_context_bridge import attach_context
    from tests.census.adapters.d07_sweep_batch04_bookings import new_room
    from tests.rbac_f6_helpers import community_member
    from tests.return_helpers import make_product

    product = make_product(world.space, name="D07 planned supply", is_consumable=True, is_public=True,
                           total_quantity=1, available_quantity=1, reorder_point=2, reorder_quantity=10)
    if name == CONSUMABLES:
        return product
    room = new_room(world)
    borrower = community_member(world.space, f"d07-supply-user-{uuid4().hex[:8]}").user
    starts = timezone.now() + timedelta(days=1)
    booking = services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                                      member=borrower, actor=world.actor)
    kit, version = kits.create_template(actor=world.actor, makerspace_id=world.space.pk, name="D07 supplies",
        lines=[{"product_id": product.pk, "quantity_per_person": 5, "kind": "consumable"}])
    kits.set_flag(actor=world.actor, makerspace_id=world.space.pk, template_id=kit.pk,
                  expected_revision=kit.revision, field="published_for_contexts", value=True)
    with transaction.atomic():
        # 1290 sweep: link the same booking owner through the ordinary plan and context writers; backend/apps/hardware_requests/contextual_equipment_execution.py:242-251 and backend/apps/separability/equipment_context_bridge.py:200-218
        tenant = Makerspace.objects.select_for_update(no_key=True).get(pk=world.space.pk)
        borrower = type(borrower).objects.select_for_update().get(pk=borrower.pk)
        plan = create_plan_locked(makerspace=tenant, borrower=borrower, actor=world.actor,
                                  kit_id=kit.pk, version_number=version.version)
        attach_context("bookings", maker=tenant, result=plan, target=booking, actor=world.actor, plan=True)
    return booking, product


def donation_row(world, name):
    # 1290 sweep: create the local campaign, linked account-backed gift and/or pledge without contacting a payment rail; backend/apps/payments/donations/views_staff.py:96-117,238-245, views_staff_area.py:79-94 and services.py:90-128
    from apps.payments.donations.identity import Donor
    from apps.payments.donations.pledges import create_pledge
    from apps.payments.donations.serializers_staff import CampaignSerializer
    from apps.payments.donations.services import create_gift, space_currency
    from tests.rbac_f6_helpers import community_member

    payload = CampaignSerializer(data={"name": "D07 giving fund", "slug": f"d07-fund-{uuid4().hex[:8]}", "kind": "fund"})
    payload.is_valid(raise_exception=True)
    campaign = payload.save(makerspace=world.space, currency=space_currency(world.space), created_by=world.actor)
    if name == "admin-donation-campaigns":
        return campaign
    person = community_member(world.space, f"d07-giver-{uuid4().hex[:8]}").user
    donor = Donor(person, "D07 giving account", person.email, person)
    if name == "admin-donation-pledges":
        return create_pledge(world.space, donor, amount=Decimal("10"), interval="monthly", campaign=campaign)
    gift, _ = create_gift(world.space, donor, amount=Decimal("10"), campaign=campaign)
    return gift


def seed(op, world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name = op.bare_name
    with boundary_tenant_write(world.space.pk):
        if name in {SHORTAGES, CONSUMABLES}:
            return inventory_rows(world, name)
        if name in DONATIONS:
            return donation_row(world, name)
        if name == "admin-chat-templates":
            # 1290 sweep: persist a staff-audience template with real registry validation; backend/apps/integrations/views_platform_chat_templates.py:36-49,63-76
            from apps.integrations.views_platform_chat_templates import ChatTemplateSerializer

            serializer = ChatTemplateSerializer(context={"makerspace": world.space}, data={
                "feature": "certifications", "event": "expiring", "text_body": "D07 training reminder"})
            serializer.is_valid(raise_exception=True)
            return serializer.save(makerspace=world.space, updated_by=world.actor)
        # 1290 sweep: save the free local day-pass product through the live writer; backend/apps/admin_api/views_guest_pass_settings.py:76-93 and backend/apps/makerspaces/guest_pass_day.py:28-50
        from apps.makerspaces.guest_pass_day import save_product

        return save_product(world.actor, world.space, {"name": "D07 day pass"})


def assert_control(op, response, witness):
    # 1290 sweep: prove the seeded supply, scoped activity, account donor or listed tenant row; backend/apps/inventory/views_consumables.py:84-89, backend/apps/operations/consumable_shortages.py:48-58 and backend/apps/payments/donations/views_staff_area.py:53-76
    name = op.bare_name
    if op.method != "GET" or name not in LISTS:
        return
    data = response.data
    if name == SHORTAGES:
        booking, product = witness
        assert ("booking", booking.pk, product.pk, 4, 10) in {
            (row["subject_kind"], row["subject_id"], row["product_id"], row["shortage_quantity"],
             row["replenishment_quantity"]) for row in data}
    elif name == CONSUMABLES:
        assert ("item", witness.pk, witness.name) in {
            (row["source"], row["id"], row["name"]) for row in data["results"]}
    elif name == "admin-donation-donors":
        assert (f"account:{witness.donor_id}", False, witness.donor_name) in {
            (row["key"], row["is_guest"], row["name"]) for row in data}
    else:
        rows = data["results"] if name == "admin-chat-templates" else data
        assert witness.pk in {row["id"] for row in rows}


def filtered_rows(op, actions):
    # 1290 sweep: inventory standing can admit a read while the booked activity or count item stays out of scope; backend/apps/operations/consumable_shortages.py:78-84 and backend/apps/inventory/consumables.py:40-48,87-95
    if op.method == "GET" and op.bare_name == SHORTAGES and "manage_bookings" not in actions:
        return []
    if op.method == "GET" and op.bare_name == CONSUMABLES and "view_inventory" not in actions:
        return {"count": 0, "next": None, "previous": None, "results": []}
    return None
