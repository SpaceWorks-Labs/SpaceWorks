"""Bind batch 12's fixture subjects to the existing role matrix."""
from contextlib import contextmanager
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch12_bookings as bookings
from tests.census.adapters import d07_sweep_batch12_people as people
from tests.census.adapters import d07_sweep_batch12_shop as shop
from tests.census.adapters import d07_sweep_batch12_spaces as spaces


CASES = bookings.CASES | people.CASES | shop.CASES | spaces.CASES
COMMITTED = spaces.NOTICES
PUBLIC_IMAGES = shop.IMAGES | {spaces.LOGO}
STORAGE = PUBLIC_IMAGES | spaces.NOTICES | people.CUTOUTS


@contextmanager
def storage(case):
    # 1290 sweep: reuse the SDK doubles while keeping the live staging and private asset owners; backend/apps/shop/views_staff_images.py:55-89 and backend/apps/notifications/notices.py:199-234,265-273
    from tests.census.adapters import d07_sweep_batch04_bookings, d07_sweep_batch05_cards, d07_sweep_batch06_media

    factory = (d07_sweep_batch06_media.cover_storage if case in PUBLIC_IMAGES else
               d07_sweep_batch04_bookings.website_storage if case in spaces.NOTICES else
               d07_sweep_batch05_cards.storage)
    with factory() as objects:
        yield objects


@contextmanager
def restore_storage(case, objects):
    # 1290 sweep: let each rolled-back attachment consume the same staged bytes left for the other roles; backend/apps/inventory/public_image_promotion.py:56-76 and backend/apps/card_designs/cutouts.py:240-275
    if case in PUBLIC_IMAGES | people.CUTOUTS:
        initial = objects.copy()
        try:
            yield
        finally:
            objects.clear()
            objects.update(initial)
    else:
        yield


def prepare_control(op, world, transport, objects):
    # 1290 sweep: keep notice uploads outside an enclosing database transaction and validate the exact wire body on both clients; backend/apps/makerspaces/public_page_assets.py:53-89 and backend/apps/bookings/views_admin_booking_create.py:60-67
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    if case in spaces.NOTICES:
        bindings, body, query, witness = spaces.notice_command(case, world, objects)
    else:
        with boundary_tenant_write(world.space.pk):
            if case in bookings.CASES:
                bindings, body, query, witness = bookings.command(case, world)
            elif case in people.CASES:
                bindings, body, query, witness = people.command(case, world, objects)
            elif case in shop.CASES:
                bindings, body, query, witness = shop.command(case, world, objects)
            elif case in spaces.FUNDRAISING:
                bindings, body, query, witness = spaces.sponsor_command(case, world, objects)
            else:
                bindings, body, query, witness = spaces.operations_command(case, world)
    if "<int:makerspace_id>" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    prepared = prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor)
    return (replace(prepared, query=query) if query is not None else prepared), witness


def for_actor(case, prepared, held):
    # 1290 sweep: exercise technician defaults inside the actor's managed area; backend/apps/maintenance/repairs/services_contacts.py:165-182
    if case == spaces.SET_DEFAULT:
        area = next(area for area, action in spaces.DIRECTORY_AREAS.items() if action in held)
        return replace(prepared, body={**prepared.body, "area": area})
    return prepared


def empty_projection(case, held):
    # 1290 sweep: staff with neither managed area nor coverage see no seeded schedule; backend/apps/maintenance/repairs/maintenance_subjects.py:143-153
    if case == spaces.SCHEDULES and not {"edit_inventory", "manage_bookings"} & held:
        return []
    return None


def assert_control(op, prepared, response, witness, held):
    case = op.bare_name, op.method
    if case in bookings.CASES:
        bookings.assert_control(case, prepared, response, witness)
    elif case in people.CASES:
        people.assert_control(case, response, witness)
    elif case in shop.CASES:
        shop.assert_control(case, prepared, response, witness)
    elif case in spaces.CASES:
        spaces.assert_control(case, prepared, response, witness, held)
