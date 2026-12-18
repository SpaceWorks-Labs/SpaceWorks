"""Seeded staff event surfaces, including policy-specific switches, on both transports."""
from datetime import time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


def series_for(space, event, actor):
    return apps.get_model("events", "EventSeries").objects.create(makerspace=space, title="Retained series",
        status="published", created_by=actor, recurrence_timezone="UTC", dtstart_local_date=event.starts_at.date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60)


KEYS = ("embed", "short_links", "space_insights", "event_saved_views", "series_passes", "series_invites",
        "venue_fees", "deposits", "desk_collect")


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", KEYS)
def test_event_switch_refuses_before_dml_and_restores_seeded_surface(key, native):
    space, client, foreign, rows = world(native)
    actor, event = rows["role"].member, rows["event"]
    kwargs, method, body, on, off = {"pk": event.pk}, "get", {}, (200, None), (404, "feature_disabled")
    if key == "embed":
        from apps.events.models_embed_policy import EventEmbedPolicy
        EventEmbedPolicy.objects.create(makerspace=space, enabled=True, allowed_origins=["https://example.test"])
        name, kwargs, off = "admin-event-embed-policy", {"makerspace_id": space.pk}, (404, "capability_disabled")
    elif key == "short_links":
        from apps.events.short_links import create
        create(event, actor=actor)
        name, off = "admin-event-short-link", (404, "capability_disabled")
    elif key == "space_insights":
        name, kwargs, body = "events-programme-admin-space-insights", {}, {"makerspace": str(space.pk)}
    elif key == "event_saved_views":
        apps.get_model("operations", "SavedView").objects.create(makerspace=space, owner=actor,
            name="Retained guest view", entity="event_guests", state={"event": str(event.pk)})
        name, kwargs = "admin-saved-views", {"makerspace_id": space.pk}
        body = {"entity": "event_guests", "event": str(event.pk)}
    elif key in {"series_passes", "series_invites"}:
        series = series_for(space, event, actor)
        kwargs = {"pk": series.pk}
        if key == "series_passes":
            apps.get_model("events", "EventPassType").objects.create(makerspace=space, series=series,
                name="Retained season pass", amount=Decimal("5"))
            name = "admin-event-series-pass-types"
        else:
            from apps.events.series_invites import add
            add(series, actor=actor, emails=[rows["membership"].user.email])
            name = "admin-event-series-invites"
    elif key == "venue_fees":
        apps.get_model("events", "EventVenueFee").objects.create(makerspace=space, event=event,
            payer=rows["membership"].user, mode="custom", amount=Decimal("5"))
        name = "admin-event-venue-fee"
    elif key == "deposits":
        apps.get_model("events", "HackathonProgrammeOptions").objects.create(event=event, deposit_amount=Decimal("5"))
        name, off = "events-programme-admin-deposits", (404, "not_found")
    else:
        name, kwargs, method = "admin-event-registration-collect-payment", {"pk": rows["registration"].pk}, "post"
        payment = apps.get_model("payments", "Payment").objects.create(makerspace=space, member=rows["registration"].member,
            subject_type="event_registration", subject_id=rows["registration"].pk, amount=Decimal("5"), currency="usd", provider="unclaimed", created_by=rows["role"].member)
        body = {"method": "cash", "reference": "Retained desk", "received_at": timezone.now().isoformat()}
    def inspect(response):
        if key == "desk_collect":
            assert response.data == {"payment_id": payment.pk, "payment_status": "pending", "checkout_url": ""}
            confirmation = apps.get_model("payments", "SettlementConfirmation").objects.get(payment=payment)
            assert (confirmation.method, confirmation.reference, confirmation.amount, confirmation.proposed_by_id) == (
                "cash", "Retained desk", Decimal("5"), actor.pk)
            assert not apps.get_model("payments", "ManualSettlement").objects.filter(payment=payment).exists()
    # 506 event/series-ID browser surfaces; 494 native selection; 481 scoped lookups.
    foreign_pair = (403, "permission_denied") if native else (404, "not_found")
    if not native and key in {"short_links", "series_passes", "series_invites", "venue_fees", "deposits", "desk_collect"}:
        from tests.accounts.superadmin_parity_helpers import bearer
        foreign = bearer(foreign.handler._force_user)
        foreign_pair = (403, "permission_denied")
    module_code = "module_disabled" if key in {"embed", "space_insights", "event_saved_views", "short_links",
        "series_passes", "series_invites", "venue_fees", "desk_collect"} else "not_found"
    missing = {**kwargs, next(iter(kwargs)): 2147483647} if kwargs else None
    prerequisites = (("events.saved_views", (404, "feature_disabled")),) if key == "event_saved_views" else ()
    http_cycle(space, client, "events." + key, name, kwargs, method=method, body=body, on=on, off=off,
        inspect=inspect, foreign=foreign, foreign_pair=foreign_pair, missing_kwargs=missing,
        missing_pair=(403, "permission_denied") if native else (404, "not_found"),
        missing_body={"makerspace": "2147483647"} if key == "space_insights" else None,
        extra_switches=(("events", (404, module_code)), *prerequisites))


@pytest.mark.parametrize("native", [False, True])
def test_deposit_settlement_switch_refuses_before_dml_and_restores_staff_decision(native):
    space, client, foreign, rows = world(native)
    event = rows["event"]
    event.ends_at, event.starts_at = timezone.now() - timedelta(hours=1), timezone.now() - timedelta(hours=3)
    event.save(update_fields=["starts_at", "ends_at"])
    options = apps.get_model("events", "HackathonProgrammeOptions").objects.create(event=event, deposit_amount=Decimal("5"))
    from apps.events.judging.deposits import SUBJECT
    payment = apps.get_model("payments", "Payment").objects.create(makerspace=space, member=rows["registration"].member,
        subject_type=SUBJECT, subject_id=rows["registration"].pk, amount=Decimal("5"), currency="usd", provider="unclaimed", created_by=rows["role"].member)
    body = {"operation_id": str(uuid4()), "expected_version": 1}
    def on(response):
        options.refresh_from_db()
        assert options.deposits_settled_at is not None
        assert options.version == 2
        assert [(row["payment_id"], row["outcome"]) for row in response.data["rows"]] == [(payment.pk, "keep")]
        payment.refresh_from_db()
        assert (payment.status, payment.provider, payment.amount) == ("pending", "unclaimed", Decimal("5"))
        logs = apps.get_model("audit", "AuditLog").objects.filter(
            makerspace=space, actor=rows["role"].member, target_type="events.event", target_id=str(event.pk))
        def audits():
            assert list(logs.filter(action="event.deposit.forfeited").values_list("meta", flat=True)) == [
                {"event_id": event.pk, "payment_id": payment.pk, "reason_code": "deposit_forfeited"}]
            assert list(logs.filter(action="event.deposit.settled").values_list("meta", flat=True)) == [
                {"event_id": event.pk, "return": 0, "void": 0, "keep": 1, "closing_payment_ids": []}]
        audits()
        from django.urls import reverse
        from tests.modules.switch_matrix_object_helpers import response_pair
        from django.core.cache import cache
        cache.clear()
        replay = client.post(reverse("events-programme-admin-deposits-settle", kwargs={"pk": event.pk}),
            body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"])
        assert response_pair(replay) == (200, None)
        assert replay.data == response.data
        audits()
    http_cycle(space, client, "events.deposits", "events-programme-admin-deposits-settle", {"pk": event.pk},
        method="post", body=body, off=(404, "not_found"), inspect=on,
        foreign=foreign, foreign_pair=(403, "permission_denied") if native else (404, "not_found"),
        extra_switches=(("events", (404, "not_found")),))
