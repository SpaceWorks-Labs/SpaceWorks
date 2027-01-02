"""Notice, sponsorship and maintenance subjects for staff controls."""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch04_bookings import new_room
from tests.census.adapters.d07_sweep_batch06_events import new_event


NOTICE_GET = ("admin-space-notice-image", "GET")
NOTICE_POST = ("admin-space-notice-image", "POST")
NOTICES = {NOTICE_GET, NOTICE_POST}
SPONSORS = ("admin-sponsors", "GET")
TIERS = ("admin-sponsor-tiers", "GET")
PERKS = ("admin-sponsor-perks", "GET")
ADD_PERK = ("admin-sponsor-perks", "POST")
EVENT_SPONSORS = ("admin-sponsor-event-sponsors", "GET")
LOGO = ("admin-sponsor-logo", "PUT")
FUNDRAISING = {SPONSORS, TIERS, PERKS, ADD_PERK, EVENT_SPONSORS, LOGO}
SCHEDULES = ("admin-subject-maintenance", "GET")
TECHS = ("admin-technicians", "GET")
DEFAULTS = ("admin-technician-defaults", "GET")
SET_DEFAULT = ("admin-technician-defaults", "POST")
OPERATIONS = {SCHEDULES, TECHS, DEFAULTS, SET_DEFAULT}
CASES = NOTICES | FUNDRAISING | OPERATIONS
ALT = "D07 workshop notice photo"
DIRECTORY_AREAS = {"inventory": "edit_inventory", "machines": "manage_machines", "rooms": "manage_bookings"}


def notice_command(case, world, objects):
    # 1290 sweep: keep the private upload's own durable transaction and serve the attached WebP; backend/apps/notifications/notices.py:199-234,265-273 and backend/apps/makerspaces/public_page_assets.py:38-89
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.notifications import notices
    from tests.census.adapters.d07_state_builders import png_bytes

    notice = notices.post(world.actor, world.space.pk, {"title": "D07 workshop notice", "audience": "members"})
    file = SimpleUploadedFile("d07-notice.png", png_bytes(), content_type="image/png")
    if case == NOTICE_POST:
        return {"pk": notice.pk}, {"file": file, "alt_text": ALT}, None, notice
    notice = notices.set_image(world.actor, world.space.pk, notice.pk, file, ALT)
    return {"pk": notice.pk}, None, None, objects[notice.image_asset.object_key]


def sponsor_command(case, world, objects):
    # 1290 sweep: seed the local rows used by sponsor collections and give a new perk exactly one owner; backend/apps/payments/donations/views_sponsors.py:40-48,97-111,142-166,250-263 and sponsors.py:84-107
    from apps.events.models import EventSponsor
    from apps.payments.donations import sponsors
    from apps.payments.donations.models import SponsorTier
    from tests.census.adapters.d07_sweep_batch06_media import stage_cover

    if case == EVENT_SPONSORS:
        event = new_event(world)
        row = EventSponsor.objects.create(event=event, makerspace=world.space, label="D07 event sponsor")
        return {}, None, None, row
    if case == TIERS:
        tier = SponsorTier.objects.create(makerspace=world.space, name=f"D07 tier {uuid4().hex[:8]}")
        return {}, None, None, tier
    sponsor = sponsors.save_sponsor(world.space, actor=world.actor, data={"name": "D07 workshop sponsor"})
    if case == LOGO:
        return {"pk": sponsor.pk}, stage_cover(sponsor, "sponsor", objects), None, sponsor
    if case == SPONSORS:
        return {}, None, None, sponsor
    description = "D07 sponsor credit"
    if case == ADD_PERK:
        return {}, {"sponsor": sponsor.pk, "description": description}, None, sponsor
    perk = sponsors.save_perk(world.space, actor=world.actor, data={"sponsor": sponsor, "description": description})
    return {}, None, None, perk


def operations_command(case, world):
    # 1290 sweep: seed item and room schedules plus a local technician and area default; backend/apps/maintenance/repairs/maintenance_subjects.py:45-65,143-153 and views_contacts.py:46-59,118-151
    from django.utils import timezone
    from apps.maintenance.repairs import maintenance_subjects, services_contacts
    from tests.return_helpers import make_product

    if case == SCHEDULES:
        schedules = {}
        subjects = {"inventory_product": make_product(world.space), "bookable_space": new_room(world)}
        for kind, subject in subjects.items():
            schedules[kind] = maintenance_subjects.create_schedule(
                world.actor, world.space, subject_type=kind, subject=subject, description="D07 service",
                interval_days=30, next_due=timezone.localdate() + timedelta(days=3))
        return {}, None, None, schedules
    contact = services_contacts.create_contact(world.actor, world.space, {"name": "D07 repair contact"})
    if case == SET_DEFAULT:
        return {}, {"area": "inventory", "contact_id": contact.pk}, None, contact
    if case == DEFAULTS:
        services_contacts.set_default(world.actor, world.space, area="inventory", contact=contact)
    return {}, None, None, contact


def assert_control(case, prepared, response, witness, held):
    # 1290 sweep: verify private image bytes, addressed sponsor or the exact area projection; backend/apps/makerspaces/website_serving.py:30-47 and backend/apps/maintenance/repairs/views_contacts.py:118-151
    from apps.inventory.public_image_storage import public_url

    if case == NOTICE_GET:
        assert response.content == witness
        assert (response["Content-Type"], response["Cache-Control"]) == ("image/webp", "private, no-store")
        return
    data = response.data
    if case == NOTICE_POST:
        assert (data["id"], data["has_image"], data["image_alt"]) == (witness.pk, True, ALT)
    elif case == LOGO:
        assert (data["id"], data["logo_url"]) == (witness.pk, public_url(prepared.body["object_key"]))
    elif case == ADD_PERK:
        assert (data["sponsor"], data["tier"], data["description"]) == (witness.pk, None, "D07 sponsor credit")
    elif case == PERKS:
        assert (witness.pk, witness.sponsor_id, witness.description) in {
            (row["id"], row["sponsor"], row["description"]) for row in data}
    elif case == EVENT_SPONSORS:
        assert (witness.pk, witness.event_id, witness.label, True, None) in {
            (row["id"], row["event_id"], row["label"], row["active"], row["linked_sponsor_id"]) for row in data}
    elif case in {SPONSORS, TIERS, TECHS}:
        assert (witness.pk, witness.name) in {(row["id"], row["name"]) for row in data}
    elif case in {DEFAULTS, SET_DEFAULT}:
        area = prepared.body["area"] if case == SET_DEFAULT else "inventory"
        assert (area, witness.pk, None, None) in {
            (row["area"], row["contact_id"], row["machine_type_id"], row["room_id"]) for row in data}
    else:
        from apps.maintenance.models import SubjectMaintenanceSchedule

        kinds = [kind for kind, action in (("inventory_product", "edit_inventory"),
                                           ("bookable_space", "manage_bookings")) if action in held]
        # The shared world also holds other builders' schedules for the same space: the list must be exactly every
        # schedule of the kinds this role may see (and none of the others), which includes the two seeded here.
        expected = set(SubjectMaintenanceSchedule.objects.filter(
            makerspace_id=witness["inventory_product"].makerspace_id, subject_type__in=kinds).values_list("pk", flat=True))
        assert {row["id"] for row in data} == expected
        assert {witness[kind].pk for kind in kinds} <= expected
