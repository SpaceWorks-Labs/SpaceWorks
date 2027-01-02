"""Staff commands replay a term edit, printer reprint, or complete desk print batch."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.audit.models import AuditLog
from apps.card_designs import staff_card_services
from apps.machines import service_queue_eta
from apps.machines.models import MachineServiceRequest
from apps.makerspaces import member_card_services
from apps.makerspaces.models import MakerspaceMembership
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_replay import world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.fixed_roles.helpers import staff_account
from tests.fork_parity.test_fx_n_jobs import term_for
from tests.fork_parity.test_fx_q_machines_requests import machine_job
from tests.l3_local.helpers import card_space, manager, member
from tests.machines.eta_helpers import world as machine_world
from tests.modules.switch_matrix_helpers import live_space
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.admin_api.views_machine_service_actions.MachineServiceReprintView:POST",
    "apps.admin_api.views_membership_desk.MembershipExtendView:POST",
    "apps.card_designs.views_print_face.MemberCardPrintFaceView:POST",
    "apps.card_designs.views_staff_card_output.StaffCardPrintFaceView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_reprint_replays_one_child_and_refuses_another_authorized_source(transport, monkeypatch):
    fixture = machine_world("d02-reprint")
    source, other = [machine_job(fixture, status="failed") for _ in range(2)]
    world = world_for(fixture.space, fixture.staff, job=source)
    # Responses rebuild the live ETA. Compare both projections at the same time.
    as_of = timezone.now()
    monkeypatch.setattr(service_queue_eta, "_now", lambda: as_of)
    route = "admin-machine-service-request-reprint"
    reprint = request(world, reverse(route, args=[source.pk]), transport=transport)
    changed = request(world, reverse(route, args=[other.pk]), transport=transport)
    assert not reprint.body and not changed.body
    changed.headers, changed.telemetry = dict(reprint.headers), reprint.telemetry
    assert reprint.headers["HTTP_IDEMPOTENCY_KEY"]
    children = MachineServiceRequest.objects.filter(reprint_of__in=[source, other])
    audits = AuditLog.objects.filter(makerspace=fixture.space, actor=fixture.staff,
                                    action="machine_service.reprint_created")
    assert children.count() == audits.count() == 0

    first = reprint.send()
    assert answer(first) == (200, None), first.data
    row = children.get()
    assert (first.data["id"], row.reprint_of_id, row.status, row.accepted_by_id, row.queued_at) == (
        row.pk, source.pk, "accepted", fixture.staff.pk, source.queued_at or source.created_at)
    assert len(row.submission_key_fingerprint) == len(row.submission_payload_fingerprint) == 64
    audit = audits.get()
    assert (audit.target_id, audit.meta["reprint_of_id"]) == (str(row.pk), source.pk)

    before = reprint.effects()
    replay = reprint.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert children.count() == audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_membership_extension_replays_original_end_and_refuses_changed_days(transport):
    space = live_space("d02-extension", {"member_accounts", "membership"})
    actor = manager(space)
    membership = community_member(space)
    term = term_for(membership, timezone.now())
    original = term.ends_at
    world = world_for(space, actor, membership=membership, term=term)
    path = reverse("admin-membership-extend", args=[membership.pk])
    extension = request(world, path, transport=transport, values={"days": 30, "reason": "Desk extension"})
    changed = extension.changed({"days": 15})
    assert changed.headers == extension.headers and extension.headers["HTTP_IDEMPOTENCY_KEY"]
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="membership.extended", target_id=str(term.pk))
    assert audits.count() == 0

    first = extension.send()
    assert answer(first) == (200, None), first.data
    term.refresh_from_db()
    assert (first.data["id"], parse_datetime(first.data["ends_at"]), term.ends_at) == (
        term.pk, original + timedelta(days=30), original + timedelta(days=30))
    receipt = audits.get().meta
    assert (receipt["membership_id"], receipt["term_id"], parse_datetime(receipt["from"]),
            parse_datetime(receipt["to"])) == (membership.pk, term.pk, original, term.ends_at)
    assert len(receipt["idempotency_key_fingerprint"]) == len(receipt["idempotency_payload_fingerprint"]) == 64

    later = request(world, path, transport=transport, values={"days": 1, "reason": "Another extension"})
    assert answer(later.send()) == (200, None)
    before = extension.effects()
    replay = extension.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    term.refresh_from_db()
    assert term.ends_at == original + timedelta(days=31) and audits.count() == 2
    unchanged(before)


@pytest.mark.parametrize("holder", ["member", "staff"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_card_print_replay_records_one_batch_and_refuses_another_card(transport, holder):
    space = card_space("d02-card-print", features=("membership.card_desk_print", "membership.staff_cards"))
    actor = manager(space)
    if holder == "member":
        card, other = [member_card_services.issue_card(actor, member(space, name)[1]) for name in ("first", "second")]
    else:
        staff = [staff_account(space, f"d02-staff-print-{index}", "event_manager") for index in (1, 2)]
        memberships = [MakerspaceMembership.staff_tracks.get(makerspace=space, user=user) for user in staff]
        card, other = [staff_card_services.live_card(row) or staff_card_services.issue(actor, row)
                       for row in memberships]
    world = world_for(space, actor, card=card)
    path = reverse(f"admin-{holder}-card-print-face", args=[card.pk])
    operation = str(uuid4())
    print_batch = request(world, path, transport=transport, values={"operation_id": operation, "card_ids": [card.pk]})
    changed = print_batch.changed({"card_ids": [card.pk, other.pk]})
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action=f"{holder}_card.printed",
                                    meta__desk_print_operation=operation)
    assert audits.count() == card.print_count == other.print_count == 0

    first = print_batch.send()
    assert answer(first) == (204, None) and first.data is None
    card.refresh_from_db()
    assert card.print_count == 1 and audits.get().target_id == str(card.pk)

    before = print_batch.effects()
    replay = print_batch.send()
    assert answer(replay) == (204, None) and replay.data is None
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "operation_id_reused"), conflict.data
    other.refresh_from_db()
    assert other.print_count == 0 and audits.count() == 1
    unchanged(before)
