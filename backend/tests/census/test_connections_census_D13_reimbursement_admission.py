"""Reimbursement admission re-reads the events switch after its initial check."""
from uuid import uuid4

import pytest

from apps.event_reimbursements.transactions import command
from apps.events import services_capabilities
from apps.events.models import Event, EventCommandReceipt, EventRegistration
from apps.makerspaces.guards import SurfaceOff
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.links_census_D13 import gate_sites
from tests.census.read_sites_census_D13 import observed
from tests.census.switches_census_D13 import flip_module, world
from tests.events.checkin_helpers import make_event
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


class AdmittedBeforePreparation(Exception):
    """Stop the probe after the real admission has completed."""


def test_reimbursement_revalidation_refuses_when_events_switch_off_after_admission(monkeypatch):
    space = world("d13-reimbursement-revalidate", {"event_reimbursements"})
    event = make_event(space)
    actor = community_member(space, "reimburse-revalidate-participant").user
    registration = EventRegistration.objects.create(
        event=event, member=actor, name=actor.display_name, email=actor.email, status="registered",
    )
    retained = (Event.objects.filter(pk=event.pk), EventRegistration.objects.filter(pk=registration.pk),
                EventCommandReceipt.objects.filter(event=event))
    before = snapshot(retained)
    required = {(path, line, key) for (_, key), rows in gate_sites().items() if key == "events"
                for path, function, line in rows
                if (path, function) == ("apps/event_reimbursements/transactions.py", "command.revalidate")}
    assert len(required) == 1
    actual_admit = services_capabilities.admit_capabilities

    def invoke(phase):
        def between_checks(target, name, **kwargs):
            assert target.pk == event.pk
            assert name == "staged_forms.transactions.command"
            if phase == "off":
                flip_module(space, "event_reimbursements", on=False)
                flip_module(space, "events", on=False)
            actual_admit(target, name, **kwargs)
            raise AdmittedBeforePreparation

        with monkeypatch.context() as patch:
            patch.setattr(services_capabilities, "admit_capabilities", between_checks)
            with command(event_id=event.pk, actor=actor, data={"operation_id": uuid4()},
                         action="programme.read", owner=True):
                pytest.fail("The probe should stop before domain writes")

    def call(phase):
        if phase == "off":
            with pytest.raises(SurfaceOff) as failure:
                invoke(phase)
            assert (failure.value.status_code, failure.value.detail["code"], failure.value.detail["module"]) == (
                404, "module_disabled", "events",
            )
        else:
            with pytest.raises(AdmittedBeforePreparation):
                invoke(phase)

    for phase in ("on", "off", "restored"):
        if phase == "restored":
            flip_module(space, "event_reimbursements", on=True)
        _, trace = observed(lambda: call(phase))
        assert required <= trace.switches, (phase, required - trace.switches)
        assert snapshot(retained) == before
