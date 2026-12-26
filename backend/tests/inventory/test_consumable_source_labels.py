"""screens-02a-r2 F7: a consumable plan says what it is for, but only to someone who may see that event or booking."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.inventory import views_consumable_sources as sources
from tests.return_helpers import authenticated_client, make_member, make_product, make_space


def test_a_plan_without_a_visible_subject_gets_an_empty_label(monkeypatch):
    starts = timezone.now()
    monkeypatch.setattr(sources, "plan_subjects", lambda actor, maker, plans: {7: ("Vinyl night", starts)})
    rows = [{"kind": "plan", "id": pk, "planned_quantity": 10, "used_quantity": 0} for pk in (7, 8)]
    named = sources.ConsumableSourceSerializer(sources._named(None, 1, rows), many=True).data
    assert [row["label"] for row in named] == ["Vinyl night", ""]
    assert named[0]["starts_at"] and named[1]["starts_at"] is None


@pytest.mark.django_db
def test_event_and_booking_names_need_event_and_booking_access():
    from apps.bookings.models import BookableSpace, Booking, BookingConsumablePlanContext
    from apps.events.models import Event, EventConsumablePlanContext
    from apps.inventory.equipment_kit_services import create_template
    from apps.inventory.models_equipment_proposals import EquipmentConsumablePlan

    space = make_space("source-labels")
    space.enabled_modules = sorted({*space.enabled_modules, "staff_admin", "events", "bookings", "public_inventory"})
    space.enabled_features = sorted({*space.enabled_features, "inventory.consumables"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    manager = make_member("labels-manager", space)
    stock = make_member("labels-stock", space, membership_role="inventory_manager", role=User.Role.REQUESTER)
    vinyl = make_product(space, name="Vinyl", is_consumable=True)
    _, version = create_template(actor=manager, makerspace_id=space.pk, name="Vinyl kit",
        lines=[{"product_id": vinyl.pk, "kind": "consumable", "quantity_per_person": 2}])

    def plan():
        return EquipmentConsumablePlan.objects.create(
            makerspace=space, borrower=manager, kit_version=version, lines=version.lines)

    starts = timezone.now() + timedelta(days=2)
    event = Event.objects.create(makerspace=space, title="Vinyl night", starts_at=starts, ends_at=starts + timedelta(hours=2))
    room = BookableSpace.objects.create(makerspace=space, name="Print room")
    booking = Booking.objects.create(space=room, name="Asha", email="asha@example.test", starts_at=starts, ends_at=starts + timedelta(hours=1))
    evening, booked, loose = plan(), plan(), plan()
    EventConsumablePlanContext.objects.create(makerspace=space, plan=evening, event=event)
    BookingConsumablePlanContext.objects.create(makerspace=space, plan=booked, booking=booking)
    url = f"/api/v1/admin/makerspace/{space.pk}/consumables/{vinyl.pk}/equipment-sources"

    def labels(actor):
        response = authenticated_client(actor).get(url)
        assert response.status_code == 200, response.content
        return {row["id"]: row["label"] for row in response.json()["results"]}

    assert labels(manager) == {evening.pk: "Vinyl night", booked.pk: "Print room", loose.pk: ""}
    assert labels(stock) == {evening.pk: "", booked.pk: "", loose.pk: ""}
