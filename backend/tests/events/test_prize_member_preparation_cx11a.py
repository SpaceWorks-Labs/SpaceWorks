"""Cold-key member admission and complete private-payload replay fingerprints."""
from types import SimpleNamespace

import pytest
from django.db import connection

from apps.encryption import preparation as pii
from apps.encryption import tenant_preparation as finance
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import services_write_boundary as boundary
from apps.events.credentials import preparation as credentials
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import make_event, make_member
from tests.events.prize_world_cx11a_a2 import prize
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
DETAILS = {"holder_name": "Prize Winner", "upi_id": "winner@bank"}
PAN = "ABCDE1234F"


def no_custody(space):
    assert connection.get_autocommit() and not connection.in_atomic_block
    assert not pii.active_preparation()
    assert not finance.holds_tenant_key(space.pk)
    assert credentials._held.get() is None
    assert boundary._held.get() is None


@pytest.fixture
def cold_world(settings):
    # Model legacy, dual-readable programme rows in a tenant that NEVER had a DEK.
    # No key deletion, held preparation or transaction surrounds the HTTP request.
    settings.PII_ENCRYPTION_ENABLED = False
    space = live_space("prize-cold", MODULE_KEYS)
    member = make_member(space, username="winner")
    outsider = make_member(space, username="outsider")
    event = make_event(space)
    config = model("HackathonConfig").objects.create(event=event, enabled=True, attendance_required=False)
    team = led_team(event, member, "Cold-key winners")
    submission = model("HackathonSubmission").objects.create(event=event, team=team, title="Cold project")
    snapshot = model("SubmissionSnapshot").objects.create(submission=submission, sequence=1,
        submitted_by=member, sealed_member_ids=[member.pk], project={"title": "Cold project"}, content_sha256="a" * 64)
    submission.current_snapshot, submission.state, submission.triage = snapshot, "submitted", "eligible"
    submission.save(update_fields=["current_snapshot", "state", "triage"])
    membership = member.makerspace_memberships.get(makerspace=space)
    rows = {"space": space, "event": event, "config": config, "snapshot": snapshot,
        "prize": model("HackathonPrize").objects.create(event=event, name="Cold prize"),
        "role": SimpleNamespace(member=member), "membership": membership}
    award, share, _ = prize(rows)
    assert not MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
    with enabled_encryption():
        settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
        yield space, member, outsider, rows, award, share


def claim_body():
    return command(0, country="IN", method="upi", details=DETAILS, pan=PAN)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation,target", [("prize-claim", "outsider"), ("prize-claim", "missing_award"),
    ("prize-claim-remove", "outsider"), ("prize-claim-remove", "missing_award"), ("prize-claim-remove", "missing_claim")])
@pytest.mark.parametrize("key", [None, "events", "events.prize_payouts", "events.prize_claims"])
def test_cold_nonowner_or_missing_target_never_prepares_or_writes(cold_world, native, operation, key, target, monkeypatch):
    space, member, outsider, rows, award, share = cold_world
    client = member_client(outsider if target == "outsider" else member, native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk,
              "award_id": award.pk + 999999 if target == "missing_award" else award.pk}
    body = claim_body() if operation == "prize-claim" else command()
    preparations = []
    real_prepare = finance.prepare_tenant_key

    def observe(*args, **kwargs):
        preparations.append((args, kwargs))
        return real_prepare(*args, **kwargs)

    monkeypatch.setattr(finance, "prepare_tenant_key", observe)
    before = domain_snapshot()
    switched = disable(space, key) if key else None
    try:
        no_custody(space)
        with no_domain_writes():
            response = send(client, "member-" + operation, kwargs, body)
        assert response_pair(response) == (404, "not_found")
        no_custody(space)
        assert preparations == []
        assert domain_snapshot() == before
        assert not MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
    finally:
        if switched:
            restore(space, *switched)
    with no_domain_writes():
        restored = send(client, "member-" + operation, kwargs, body)
    assert response_pair(restored) == (404, "not_found")
    assert preparations == []
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.prize_payouts", "events.prize_claims"])
def test_cold_winner_gate_precedes_key_creation_then_real_encrypted_claim_restores(cold_world, native, key):
    space, member, _, rows, award, share = cold_world
    client = member_client(member, native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    body, before = claim_body(), domain_snapshot()
    field, original = disable(space, key)
    no_custody(space)
    with no_domain_writes():
        refused = send(client, "member-prize-claim", kwargs, body)
    assert response_pair(refused) == (404, "not_found")
    assert not MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
    assert domain_snapshot() == before
    restore(space, field, original)
    admitted = send(client, "member-prize-claim", kwargs, body)
    assert response_pair(admitted) == (200, None)
    no_custody(space)
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space, status="active").count() == 1
    assert audits(space, member, "event.prize.claim_submitted").count() == 1
    assert all(is_envelope(value) for value in model("HackathonPrizeClaim").objects.filter(
        share=share).values_list("details", "pan").get())
    # Removal reuses existing custody material and remains a real encrypted mutation.
    removed = send(client, "member-prize-claim-remove", kwargs, command(admitted.data["version"]))
    assert response_pair(removed) == (200, None)
    assert removed.data["state"] == "not_given"
    assert audits(space, member, "event.prize.claim_removed").count() == 1
    no_custody(space)
