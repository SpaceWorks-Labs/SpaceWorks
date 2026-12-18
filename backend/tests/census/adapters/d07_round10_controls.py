"""Round 10 role controls that need domain state beyond a valid serializer body."""
from uuid import uuid4

from tests.census.adapters.d07_factory import prepare
from tests.census.inventory_census_D07 import answer

PRINTER_QUEUE = "admin-machine-service-public-printer-queue"
SHOWCASE_HIDE = "admin-showcase-hide"
CONSUMPTION = "admin-machine-consumption-log"
DISPLAY_PLAYERS = "admin-presence-display-players"
SHOP_REPORT = "admin-shop-report"
PRINT_FACES = {"admin-member-card-print-face", "admin-staff-card-print-face"}
CASES = {
    (PRINTER_QUEUE, "GET"), (PRINTER_QUEUE, "POST"), (SHOWCASE_HIDE, "GET"),
    (CONSUMPTION, "POST"), (DISPLAY_PLAYERS, "PUT"), (SHOP_REPORT, "GET"),
} | {(name, "POST") for name in PRINT_FACES}


def printer_queue(op, world):
    from apps.machines.models import MachineType
    from apps.machines.printer_capabilities import PRINTER_CONFIG, PRINTER_SLUG, resolve_global_printer_type
    from apps.machines.service_public_queue import enable_public_queue

    kind = resolve_global_printer_type() or MachineType.objects.create(
        slug=PRINTER_SLUG, name="3D printer", is_builtin=True, managing_action="manage_printing",
        capability_config=PRINTER_CONFIG)
    queue = enable_public_queue(world.space, world.actor)
    assert (queue.machine_type_id, queue.is_active) == (kind.pk, True)
    return {}, {"enabled": False} if op.method == "POST" else None, queue


def grant_printer_type(world, prepared, client, refuse):
    from apps.machines.models_membership_scope import MembershipMachineTypeScope
    from apps.machines.printer_capabilities import resolve_global_printer_type
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    membership = MakerspaceMembership.staff_tracks.get(makerspace=world.home, user=world.actors["machine_manager"])
    kind = resolve_global_printer_type()
    assert not membership.machine_type_scopes.filter(machine_type=kind).exists()
    denied = refuse(client, prepared)
    assert answer(denied) == (403, "permission_denied"), denied.data
    with boundary_tenant_write(world.home.pk):
        MembershipMachineTypeScope.objects.create(membership=membership, machine_type=kind)


def hide_control(world):
    from apps.makerspaces.models_showcase import ShowcaseHide
    from tests.rbac_f6_helpers import community_member

    holder = community_member(world.space, "d07-showcase-hidden")
    hide = ShowcaseHide.objects.create(makerspace=world.space, membership=holder, kind="skill",
                                       skill_key="soldering", reason="D07 moderation reason", hidden_by=world.actor)
    return {"pk": hide.pk}, None, hide


def print_control(name, world):
    from tests.census.adapters.d07_sweep_batch04_cards import new_card
    from tests.census.adapters.d07_sweep_batch12_people import CARD_LIST, card_command
    from tests.shop.helpers import switch

    space = type(world.space).objects.get(pk=world.space.pk)
    switch(space, "membership.card_desk_print")
    if name == "admin-member-card-print-face":
        card = new_card(world)
    else:
        switch(space, "membership.staff_cards")
        _, _, _, card = card_command(CARD_LIST, world, None)
    return {"pk": card.pk}, {"operation_id": str(uuid4()), "card_ids": [card.pk]}, card


def consumption_control(world):
    from apps.machines.services_consumables import link_consumable
    from tests.census.adapters.d07_sweep_batch07_equipment import local_machine, quantity_product

    machine = local_machine(world)
    product = quantity_product(world)
    link = link_consumable(machine, world.actor, measurement="count", product=product)
    return {"pk": machine.pk, "cid": link.pk}, {"quantity": 1}, link


def display_control(world, settings):
    from cryptography.fernet import Fernet

    from apps.presence.display_pairing import rotate_link
    from apps.presence.models_anthias import AnthiasPlayer
    from apps.presence.models_display import DisplayScreen
    from tests.census.adapters.d07_models import local_row

    settings.PUBLIC_APP_BASE_URL = "https://display.example.test"
    if not settings.API_CLIENT_ENC_KEY:
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    screen = local_row(DisplayScreen, world)
    screen, _ = rotate_link(world.actor, world.space, screen.pk)
    player = local_row(AnthiasPlayer, world)
    return {"pk": screen.pk}, {"player_ids": [player.pk]}, screen


def shop_control(world):
    from apps.shop.services_pos import pos_sale
    from tests.shop.helpers import line, product, switch

    space = type(world.space).objects.get(pk=world.space.pk)
    switch(space, "charges.enabled", "charges.shop")
    _, variant = product(space, world.actor, price="80.00")
    order = pos_sale(space, actor=world.actor, lines=[line(variant)], method="upi", reference="D07 report")
    return {}, None, order


def prepare_control(op, world, transport, settings):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name = op.bare_name
    with boundary_tenant_write(world.space.pk):
        if name in PRINT_FACES:
            bindings, body, witness = print_control(name, world)
        elif name == PRINTER_QUEUE:
            bindings, body, witness = printer_queue(op, world)
        elif name == SHOWCASE_HIDE:
            bindings, body, witness = hide_control(world)
        elif name == CONSUMPTION:
            bindings, body, witness = consumption_control(world)
        elif name == DISPLAY_PLAYERS:
            bindings, body, witness = display_control(world, settings)
        else:
            assert name == SHOP_REPORT
            bindings, body, witness = shop_control(world)
    return prepare(op, world, transport=transport, bindings=bindings, values=body,
                   seed_family=False, route_defaults=False), witness


def assert_control(op, prepared, response, witness):
    from decimal import Decimal

    data = response.data
    if op.bare_name == PRINTER_QUEUE:
        assert data == {"id": witness.pk, "enabled": op.method == "GET"}
    elif op.bare_name == SHOWCASE_HIDE:
        assert (data["id"], data["membership_id"], data["skill_key"], data["reason"]) == (
            witness.pk, witness.membership_id, witness.skill_key, witness.reason)
        assert response["Cache-Control"] == "private, no-store"
    elif op.bare_name == CONSUMPTION:
        assert (data["id"], data["product"], data["available"]) == (
            witness.pk, witness.product_id, 4)
    elif op.bare_name == DISPLAY_PLAYERS:
        assert (data["id"], data["player_ids"], data["has_link"], data["url"]) == (
            witness.pk, prepared.body["player_ids"], True, "")
    elif op.bare_name == SHOP_REPORT:
        report, = data["by_currency"]
        assert (report["currency"], report["totals"]["orders"], Decimal(report["totals"]["sales"])) == (
            witness.currency, 1, witness.amount_due)


def assert_aggregate_download_refused(op, world, roles, transport):
    from django.core.cache import cache
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
    from tests.census.inventory_census_D07 import kwargs_for, url_for
    from tests.census.test_report_export_roles_census_D07 import redeem, ticket_for

    url = url_for(op, {**kwargs_for(op), "report_key": "recently-added"})
    before = domain_audit_count()
    for role in roles:
        cache.clear()
        browser = world.transports[role.slug]["browser"]
        ticket = ticket_for(browser, url)
        with no_domain_writes(route_name=op.bare_name):
            if transport == "native":
                native = world.transports[role.slug]["native"]
                refused = native.post(url, "ticket=", content_type="application/x-www-form-urlencoded")
                assert answer(refused) == (401, "report_download_ticket_invalid"), refused.data
            refused = redeem(browser, url, str(ticket))
            assert answer(refused) == (403, "permission_denied"), refused.data
    assert domain_audit_count() == before
