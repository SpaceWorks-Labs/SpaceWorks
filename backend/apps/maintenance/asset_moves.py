"""Maintenance restrictions for a locked inventory-unit transfer."""
from django.utils import timezone
from django.utils.translation import gettext

from apps.boxes.exceptions import Conflict
from apps.inventory.models import InventoryAsset
from apps.maintenance.models import IssueReport, SubjectMaintenanceSchedule, WorkOrder


def locked_asset_subject(space_id, asset_id):
    return InventoryAsset.objects.select_for_update(no_key=True).filter(
        pk=asset_id, makerspace_id=space_id,
    ).first()


def prepare_asset_move(asset):
    """Leave history with the source and stop future reminders for the moved unit."""
    scope = {"makerspace_id": asset.makerspace_id, "asset_id": asset.pk}
    open_orders = WorkOrder.objects.filter(**scope).exclude(
        status__in=(WorkOrder.Status.DONE, WorkOrder.Status.CANCELLED),
    )
    open_issues = IssueReport.objects.filter(**scope, state__in=IssueReport.OPEN_STATES)
    if open_orders.exists() or open_issues.exists():
        raise Conflict(gettext("Close open maintenance and repairs before moving this unit."),
                       code="asset_has_open_maintenance")
    schedules = SubjectMaintenanceSchedule.objects.filter(**scope)
    schedule_ids = list(schedules.select_for_update().order_by("pk").filter(is_active=True)
                        .values_list("pk", flat=True))
    schedules.filter(pk__in=schedule_ids).update(is_active=False, updated_at=timezone.now())
    return schedule_ids
