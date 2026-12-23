"""persona-fx-machines F9: a usage schedule past its hours is counted on the tile and overdue in the list."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.maintenance import services
from apps.machines.models import MachineUsageEntry
from apps.operations.dashboard_counts import build_dashboard
from tests.maintenance.helpers import make_machine_setup
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_usage_schedule_past_its_hours_is_on_the_tile_and_overdue_for_the_technician():
    space, actor, machine, _ = make_machine_setup("fx-usage-due")
    space.enabled_features = sorted(set(space.enabled_features) | {"maintenance.meters", "machines.maintenance"})
    space.save(update_fields=["enabled_features"])
    schedule = services.create_schedule(machine, actor=actor, description="Lubricate", interval_days=30,
                                        next_due=timezone.localdate() + timedelta(days=30), trigger="usage",
                                        usage_hours=Decimal("50"))
    MachineUsageEntry.objects.create(machine=machine, hours=Decimal("60"))
    assert build_dashboard(space, actor=actor)["maintenance_overdue"] == 1
    response = authenticated_client(actor).get(reverse("admin-my-maintenance", args=[space.pk]))
    assert response.status_code == 200, response.content
    row = next(item for item in response.json()["machine_schedules"] if item["id"] == schedule.pk)
    assert row["overdue"] is True and row["trigger"] == "usage"
    assert Decimal(row["meter_hours"]) == Decimal("60") and Decimal(row["usage_hours"]) == Decimal("50")
