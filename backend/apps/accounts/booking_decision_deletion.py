"""Exact-row creator erasure before authorized hard deletion of a person."""
from django.apps import apps
from django.db import connection, transaction

from apps.core.lock_order import lock_makerspace_rows


def creator_tenant_ids(user_ids):
    model = apps.get_model("events", "EventBookingDecision")
    return set(model.objects.filter(creator_id__in=user_ids).values_list("makerspace_id", flat=True))


def admit_creator_cleanup(user_ids):
    tenant_ids = creator_tenant_ids(user_ids)
    list(lock_makerspace_rows(tenant_ids, role="write", no_key=True, archived_cleanup=tenant_ids))
    return tenant_ids


def clear_booking_decision_creators(user_ids, tenant_ids):
    """Caller holds the admitted tenants and person rows until deletion commits."""
    if not creator_tenant_ids(user_ids) <= tenant_ids:
        raise RuntimeError("Booking decision creator changed during deletion.")
    model = apps.get_model("events", "EventBookingDecision")  # Retention model remains installed.
    rows = model.objects.select_for_update(of=("self",)).filter(creator_id__in=user_ids).order_by("pk")
    for row in rows.iterator():
        # Rollback to this savepoint restores transaction-local settings even on SQL failure.
        with transaction.atomic():
            with connection.cursor() as cursor:
                for key, value in (("row", row.pk), ("maker", row.makerspace_id), ("user", row.creator_id)):
                    cursor.execute("SELECT set_config(%s, %s, true)", ["app.booking_decision_creator_" + key, str(value)])
            changed = model.objects.filter(pk=row.pk, makerspace_id=row.makerspace_id,
                                           creator_id=row.creator_id).update(creator_id=None, intent={"version": 1, "unavailable": True})
            if changed != 1:
                raise RuntimeError("Booking decision creator changed during deletion.")
            with connection.cursor() as cursor:
                for key in ("row", "maker", "user"):
                    cursor.execute("SELECT set_config(%s, '', true)", ["app.booking_decision_creator_" + key])
