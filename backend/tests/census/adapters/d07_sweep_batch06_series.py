"""Recurring series with actual occurrences, allowlists and two-tenant invitations."""
from datetime import timedelta


COLLABORATION = {
    ("admin-event-series-collaboration-inbox", "GET"), ("admin-event-series-collaboration-respond", "POST"),
    ("admin-event-series-collaborators", "GET"), ("admin-event-series-collaborators", "PUT"),
}
CASES = COLLABORATION | {
    ("admin-event-series-cancel", "POST"), ("admin-event-series-complete", "POST"),
    ("admin-event-series-detail", "PATCH"), ("admin-event-series-list-create", "POST"),
    ("admin-event-series-invite-revoke", "POST"),
}


def series_values(start):
    # 1290 sweep: send a finite recurrence with its local date/time and timezone in the proper fields; backend/apps/events/serializers_series.py:53-58 and services_recurrence.py:141-150
    # persona-fx-events-r2 F12: `accounts`, since `members` is refused while the world space lacks membership (2150).
    return {"title": "D07 recurring workshop", "location": "Workshop", "registration_audience": "accounts",
            "recurrence_timezone": "UTC", "recurrence_rule": "FREQ=WEEKLY;COUNT=1",
            "dtstart_local_date": start.date().isoformat(), "dtstart_local_time": "12:00:00",
            "duration_minutes": 60}


def create_series(world, start):
    from datetime import date, time
    from apps.events.services_series import create_series as create

    values = series_values(start)
    values.update(dtstart_local_date=date.fromisoformat(values["dtstart_local_date"]),
                  dtstart_local_time=time.fromisoformat(values["dtstart_local_time"]))
    row, occurrences = create(makerspace=world.space, actor=world.actor, **values)
    assert len(occurrences) == 1
    return row, occurrences[0]


def collaboration(name, method, world, away, start):
    # 1290 sweep: address the owned side of a real invitation between two active event tenants; backend/apps/events/views_series_collaboration.py:38-79,105-131
    from apps.events.services_series_collaboration import invite_collaborators
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    incoming = name in {"admin-event-series-collaboration-inbox", "admin-event-series-collaboration-respond"}
    host, partner = (away, world.space) if incoming else (world, away.space)
    with boundary_tenant_write(host.space.pk):
        series, _ = create_series(host, start)
        if method == "PUT":
            return {"pk": series.pk}, {"slugs": [partner.slug]}, (series.pk, partner.pk)
        row, = invite_collaborators(series, actor=host.actor, slugs=[partner.slug])
    if name.endswith("respond"):
        return {"pk": row.pk}, {"accept": True}, row
    return ({"makerspace_id": partner.pk} if incoming else {"pk": series.pk}), None, row


def command(op, world, away):
    from django.utils import timezone
    from apps.events import services, services_series
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02b_chain import at

    name, method = case = (op.bare_name, op.method)
    now = timezone.now()
    future = now + timedelta(days=3)
    if case in COLLABORATION:
        return collaboration(name, method, world, away, future)
    if name == "admin-event-series-list-create":
        return {}, series_values(future), world.space
    with boundary_tenant_write(world.space.pk):
        if name == "admin-event-series-complete":
            # 1290 sweep: exhaust finite recurrence and complete the occurrence before completing the series; backend/apps/events/services_series_lifecycle.py:74-87
            with at(now - timedelta(days=7)):
                series, occurrence = create_series(world, now - timedelta(days=4))
                services_series.publish_series(series, actor=world.actor)
            services.complete(occurrence, actor=world.actor)
        else:
            series, _ = create_series(world, future)
        if name == "admin-event-series-cancel":
            # 1290 sweep: cancel a published series with a published occurrence; backend/apps/events/services_series_lifecycle.py:17-45,52-70
            services_series.publish_series(series, actor=world.actor)
        if name == "admin-event-series-invite-revoke":
            # 1290 sweep: use a series-owned email allowlist entry; backend/apps/events/series_invites.py:42-68 and views_series_invites.py:71-81
            from apps.events.series_invites import add

            (invite,), skipped = add(series, actor=world.actor, emails=["d07-series-guest@example.test"])
            assert skipped == 0
            return {"pk": invite.pk}, None, invite
    # The factory validates the full documented serializer; resubmit the same schedule on PATCH.
    body = {**series_values(future), "title": "D07 revised workshop"} if method == "PATCH" else None
    return {"pk": series.pk}, body, series


def assert_control(op, response, witness):
    # 1290 sweep: assert the specific invitation, occurrence count and resulting series state; backend/apps/events/views_series.py:64-70,172-177 and views_series_collaboration.py:64-79,105-131
    name, method = case = (op.bare_name, op.method)
    if case not in CASES:
        return
    data = response.data
    if name == "admin-event-series-collaborators" and method == "PUT":
        assert [(row["series_id"], row["makerspace_id"], row["status"]) for row in data] == [(*witness, "invited")]
    elif name == "admin-event-series-collaboration-respond":
        assert (data["id"], data["series_id"], data["status"]) == (witness.pk, witness.series_id, "accepted")
    elif case in COLLABORATION:
        assert [(row["id"], row["series_id"], row["status"]) for row in data] == [(witness.pk, witness.series_id, "invited")]
    elif name == "admin-event-series-invite-revoke":
        assert data["id"] == witness.pk and data["revoked_at"]
    elif name == "admin-event-series-list-create":
        assert (data["series"]["makerspace_id"], data["series"]["status"]) == (witness.pk, "draft")
        assert len(data["created_occurrence_ids"]) == data["affected_count"] == 1
    else:
        assert data["series"]["id"] == witness.pk
        if name == "admin-event-series-cancel":
            assert (data["series"]["status"], data["affected_count"]) == ("cancelled", 1)
        elif name == "admin-event-series-complete":
            assert data["series"]["status"] == "completed"
        else:
            assert data["series"]["title"] == "D07 revised workshop"
