"""Ticket designs are an optional part of the shared designs response, not a separate URL."""
import pytest
from django.apps import apps

from apps.card_designs.resolution import get_or_create
from tests.modules.switch_gap_helpers_cx11a import http_cycle
from tests.modules.test_switch_matrix_objects_ev_world import world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from django.urls import reverse

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
def test_ticket_design_switch_hides_only_ticket_design_and_restores_same_design(native):
    space, client, foreign, rows = world(native)
    if not native:
        from tests.accounts.superadmin_parity_helpers import bearer
        foreign = bearer(foreign.handler._force_user)
    ticket = apps.get_model("events", "EventTicketType").objects.create(makerspace=space, event=rows["event"], name="Retained ticket")
    design, _ = get_or_create(space, "event_ticket", event=rows["event"], ticket_type=ticket, actor=rows["role"].member)
    def on(response):
        assert set(response.data) == {"event_ticket"}
        assert response.data["event_ticket"]["id"] == design.pk
    def off(response):
        assert response.data == {}
    kwargs = {"pk": rows["event"].pk}
    missing = {"pk": 2147483647}
    def foreign_missing(enabled, switched):
        with no_domain_writes():
            actual = foreign.get(reverse("admin-event-card-designs", kwargs=kwargs))
            absent = foreign.get(reverse("admin-event-card-designs", kwargs=missing))
        assert response_pair(actual) == (403, "permission_denied")
        assert response_pair(absent) == (403, "permission_denied")
        # 506/524: browser surface refusals are byte-identical; native grants
        # retain their separate tenant-binding refusal (494).
        if not native:
            assert actual.content == absent.content
    def off_projection(response):
        if response.status_code == 200:
            off(response)
    http_cycle(space, client, "events.ticket_designs", "admin-event-card-designs", kwargs,
        body={"ticket_type": str(ticket.pk)}, off=(200, None), inspect=on, inspect_off=off_projection,
        foreign=foreign, foreign_pair=(403, "permission_denied"),
        missing_kwargs=missing, missing_pair=(403, "permission_denied") if native else (404, "not_found"),
        extra_switches=(("events", (404, "module_disabled")), ("events.id_cards", (404, "feature_disabled"))),
        observe=foreign_missing)
