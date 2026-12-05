"""Bodyless natural project key records one owed charge with no online provider."""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.events.judging.models_options import HackathonProgrammeOptions
from apps.events.submissions.workflow import command as project_command
from apps.payments.models import Payment
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_payments]
CASES = {"apps.events.submissions.views_fees.EntryFeeView:POST": ("same",)}


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_entry_fee_retry_preserves_the_first_debt_and_its_frozen_price(replay_world, transport):
    from uuid import uuid4
    world, event, team = replay_world, replay_world.objects["event"], replay_world.objects["hackathon_team"]
    saved = project_command(actor=world.actor, event_id=event.pk, team_id=team.pk,
        operation_id=str(uuid4()), expected_version=0, action="save", data={"title": "D02 entry",
            "ai_declaration": {"used": False, "details": ""}, "reuse_declaration": {"used": False, "details": ""}})
    HackathonProgrammeOptions.objects.create(event=event, entry_fee=Decimal("12.50"))
    world.space.enabled_modules = [key for key in world.space.enabled_modules if key != "payments"]
    world.space.save(update_fields=["enabled_modules"])
    url = reverse("events-programme-member-teams-entry-fee", kwargs={
        "makerspace_id": world.space.pk, "pk": event.pk, "team_id": team.pk})
    command = request(world, url, transport=transport)
    assert command.body is None and command.prepared.serializer is None
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    payment = Payment.objects.get(pk=first.data["payment_id"])
    assert (payment.makerspace_id, payment.member_id, payment.subject_type, payment.subject_id,
            payment.amount, payment.currency, payment.status, payment.provider) == (
        world.space.pk, world.actor.pk, "submission_fee", saved["id"], Decimal("12.50"), "usd", "pending", "unclaimed")
    assert first.data == {"required": True, "amount": Decimal("12.50"), "payment_id": payment.pk,
                          "status": "pending", "currency": "usd", "before_stage": 1}
    assert Payment.objects.filter(subject_type="submission_fee", subject_id=saved["id"], makerspace=world.space).count() == 1
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before)
