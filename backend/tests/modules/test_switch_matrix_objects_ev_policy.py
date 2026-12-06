"""Policy switches change behavior instead of removing their shared object route."""
from decimal import Decimal

import pytest
from django.apps import apps
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_object_helpers import response_pair, retained
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
def test_crew_kind_filter_off_is_inert_and_on_restores_the_same_rows(native):
    space, client, _foreign, objects = world(native)
    model = apps.get_model("events", "EventCrewMember")
    first = model.objects.create(event=objects["event"], makerspace=space,
        member=objects["membership"].user, kind="mentor")
    model.objects.create(event=objects["event"], makerspace=space,
        member=objects["role"].member, kind="judge")
    url = reverse("events-programme-admin-crew", kwargs={"pk": objects["event"].pk})
    before = domain_snapshot()
    original = list(space.enabled_features)
    for enabled in (True, False, True):
        if not enabled:
            disable(space, "events.crew_kinds")
        else:
            space.enabled_features = original
            space.save(update_fields=["enabled_features"])
        with no_domain_writes():
            response = client.get(url, {"kind": "mentor"})
        assert response_pair(response) == (200, None)
        expected = {first.pk} if enabled else set(model.objects.filter(event=objects["event"]).values_list("pk", flat=True))
        assert {row["id"] for row in response.data} == expected
        assert domain_snapshot() == before


@pytest.mark.parametrize("key,column", [("events.entry_fees", "entry_fee"),
    ("events.paid_teams", "team_fee"), ("events.deposits", "deposit_amount")])
def test_fee_policy_off_selects_no_fee_and_on_restores_the_stored_amount(key, column):
    from apps.events.hackathons.team_payments import team_fee
    from apps.events.judging.deposits import deposit_amount
    from apps.events.submissions.entry_fees import entry_fee

    space, _client, _foreign, objects = world(False)
    apps.get_model("events", "HackathonProgrammeOptions").objects.create(
        event=objects["event"], **{column: Decimal("5.00")})
    calculate = {"entry_fee": entry_fee, "team_fee": team_fee, "deposit_amount": deposit_amount}[column]
    event = objects["event"]
    event.makerspace = space
    before = domain_snapshot()
    with no_writes():
        assert calculate(event) == Decimal("5.00")
    field, original = disable(space, key)
    with no_writes():
        assert calculate(event) is None
    assert domain_snapshot() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    with no_writes():
        assert calculate(event) == Decimal("5.00")
    assert domain_snapshot() == before


def test_staff_card_auto_issue_off_writes_nothing_and_on_issues_once_then_retains_it():
    from apps.card_designs.staff_card_hooks import after_roles_changed

    space, _client, _foreign, objects = world(False)
    tech = make_staff(space, username="cx11a-auto-tech", role_slug="technician", access_status="active")
    membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=tech)
    actor = objects["role"].member
    field, original = disable(space, "membership.staff_cards_auto_issue")
    before = domain_snapshot()
    with no_writes():
        assert after_roles_changed(actor, membership) is None
    assert domain_snapshot() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    membership.makerspace = space
    card = after_roles_changed(actor, membership)
    assert card is not None
    assert AuditLog.objects.filter(action="staff_card.auto_issued", target_id=str(card.pk), makerspace=space).count() == 1
    assert after_roles_changed(actor, membership) is None
    rows = retained({"card": card})
    disable(space, "membership.staff_cards_auto_issue")
    before = domain_snapshot()
    with no_writes():
        assert after_roles_changed(actor, membership) is None
    assert retained({"card": card}) == rows
    assert domain_snapshot() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    with no_writes():
        assert after_roles_changed(actor, membership) is None
    assert retained({"card": card}) == rows
    assert domain_snapshot() == before


def test_monthly_summary_worker_skips_off_and_restores_the_same_schedule():
    from apps.makerspaces import membership_summary
    from apps.operations.report_registry import REPORT_REGISTRY
    from apps.operations.report_schedule_services import _skip_reason

    space, _client, _foreign, objects = world(False)
    membership_summary.set_enabled(objects["role"].member, space, True)
    schedule = membership_summary.schedule_for(space)
    assert schedule.report_key == "membership-monthly-summary"
    stored = type(schedule).objects.filter(pk=schedule.pk).values().get()
    definition = REPORT_REGISTRY[schedule.report_key]
    field, original = disable(space, "membership.monthly_summary")
    # Re-resolve its related tenant: the worker must read the live switch state.
    schedule = type(schedule).objects.select_related("makerspace").get(pk=schedule.pk)
    with no_writes():
        assert _skip_reason(schedule, definition) == "feature_disabled:membership.monthly_summary"
    assert type(schedule).objects.filter(pk=schedule.pk).values().get() == stored
    setattr(space, field, original)
    space.save(update_fields=[field])
    schedule = type(schedule).objects.select_related("makerspace").get(pk=schedule.pk)
    with no_writes():
        assert _skip_reason(schedule, definition) == ""
    assert type(schedule).objects.filter(pk=schedule.pk).values().get() == stored
