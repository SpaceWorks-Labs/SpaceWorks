"""Inline child admission survives each preparing engine and the final/replay boundary."""
from contextlib import contextmanager

import pytest

from apps.accounts.saved_details.models import SavedDetailUpdateIntent
from apps.encryption.models import AccountPiiKey
from apps.event_reimbursements.models import GrantRequest
from apps.events import inline_forms, services_write_boundary, services_capabilities
from apps.encryption import preparation, services as encryption_services
from apps.events.models import EventCommandReceipt, HackathonApplication
from apps.events.programme import prepared_forms
from tests.event_reimbursements.conftest import cmd, make_world  # noqa: F401
from tests.event_reimbursements.helpers import block
from tests.events.route_helpers_cx11a_a3 import send
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, block_preparation, no_custody
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(world):
    return (retained(world.space), list(AccountPiiKey.objects.order_by("pk").values()),
        list(SavedDetailUpdateIntent.objects.order_by("pk").values()),
        list(GrantRequest.objects.filter(event=world.event).order_by("pk").values()))


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("entry,replay", [("form", False), ("inline", False), ("writer", False),
                                        ("writer", True), ("locked", False), ("locked", True)])
def test_inline_reimbursement_is_readmitted_before_every_preparation_and_before_receipt_replay(
        make_world, native, cold, entry, replay, monkeypatch):
    world = make_world(hackathon=True)
    client = member_client(world.owner, native)
    data = cmd(event_date_revision=world.event.event_date_revision,
        form={"schema_version": 2, "form_id": "application", "revision": 1}, answers={}, derivations={},
        save_choices={}, saved_detail_versions={}, coc={"revision": 1, "accepted": True},
        reimbursement_request=block(world))
    kwargs = {"makerspace_id": world.space.pk, "pk": world.event.pk}
    def invoke():
        return send(client, "member-application-submit", kwargs, data)
    first = invoke() if replay else None
    if replay:
        assert response_pair(first) == (201, None), first.data
    module, name = ((prepared_forms, "prepare") if entry == "form" else
        (inline_forms, "prepare") if entry == "inline" else
        (services_capabilities, "admit_capabilities") if entry == "locked" else (services_write_boundary, "write_boundary"))
    original, switched, frozen, attempts = getattr(module, name), [], [], []
    with encrypted(world, cold):
        @contextmanager
        def denied():
            switched.append(disable(world.space, "event_reimbursements"))
            frozen.append(snapshot(world))
            with monkeypatch.context() as blocked:
                calls = [] if entry == "locked" else block_preparation(blocked, world)
                def forbidden(*args, **kwargs):
                    calls.append("private preparation")
                    pytest.fail("Disabled inline child reached source/account-key preparation")
                blocked.setattr(prepared_forms, "prepare_derivations", forbidden)
                blocked.setattr(prepared_forms, "prepare_saved_detail_intent", forbidden)
                blocked.setattr(preparation, "prepare_tenants", forbidden)
                blocked.setattr(encryption_services, "configured_broker", forbidden)
                blocked.setattr(encryption_services, "broker_for_backend", forbidden)
                attempts.append(calls)
                with no_writes(http=True):
                    yield
        def changed(*args, **values):
            with denied():
                return original(*args, **values)
        @contextmanager
        def changed_writer(*args, **values):
            with denied(), original(*args, **values):
                yield
        admissions = []
        def changed_admission(target, command, **values):
            if command == "hackathons.admission_workflow.save_application":
                admissions.append(command)
                if len(admissions) == 3:  # Outer preflight, writer preflight, locked repeat.
                    with denied():
                        return original(target, command, **values)
            return original(target, command, **values)
        with monkeypatch.context() as timing:
            timing.setattr(module, name, changed_admission if entry == "locked" else
                changed_writer if entry == "writer" else changed)
            assert response_pair(invoke()) == (409, "reimbursement_unavailable")
        assert len(switched) == 1 and attempts == [[]]
        assert snapshot(world) == frozen[0]
        no_custody(world)
        restore(world.space, *switched[0])
        restored = invoke()
        assert response_pair(restored) == (201, None), restored.data
        if replay:
            assert restored.data == first.data
        app = HackathonApplication.objects.get(event=world.event, member=world.owner)
        grant = GrantRequest.objects.get(event=world.event, member=world.owner)
        assert (grant.application_id, grant.registration_id, grant.request_phase, grant.state) == (
            app.pk, app.registration_id, "application", "requested")
        assert EventCommandReceipt.objects.filter(event=world.event, actor=world.owner,
            operation_uuid=data["operation_id"]).count() == 1
        from apps.audit.models import AuditLog
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
            action="event.reimbursement.requested", target_id=str(grant.pk)).count() == 1
        assert AuditLog.objects.filter(makerspace=world.space, actor=world.owner,
            action="event.hackathon.application_submitted", target_id=str(app.pk)).count() == 1
        no_custody(world)
