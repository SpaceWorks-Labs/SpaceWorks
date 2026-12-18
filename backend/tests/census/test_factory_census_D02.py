"""Every uncovered live replay command must attempt the shared factory on both JWTs.

Unsupported worlds/protocols/oracles are ordinary named failures. An admitted
replay needs a successful baseline. Session-only commands also prove exact
native refusals using fully validated bodies.
"""
import pytest

from tests.census.adapters.d02_contracts import receipt_contract, success_status
from tests.census.adapters.d02_dispatch import contract_key, prepare, seeded_world, uncovered_operations
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, print_store, seed_context  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract, pytest.mark.area_audit]
OPERATIONS = uncovered_operations()
CLAIM_REVIEW = "admin-event-reimbursement-claim-review"
CASES = (
    "apps.events.contributions.views_sponsor_management.SponsorListView:POST",
    "apps.events.contributions.views_sponsor_management.SponsorDetailView:PATCH",
    "apps.events.contributions.views_sponsor_management.SponsorDetailView:DELETE",
    "apps.maintenance.repairs.views_member.MemberIssueListView:POST",
)


@pytest.fixture
def factory_case_world(request):
    from django.db import connection
    from tests.encryption.conftest import enabled_encryption

    # Mandatory finance preparation checks in_atomic_block, including TestCase
    # blocks. A fresh committed world also prevents stale child pointers leaking
    # between parameters. pytest-django flushes it after this function.
    assert connection.get_autocommit() and not connection.in_atomic_block
    from cryptography.fernet import Fernet
    from django.test import override_settings

    # The member saved-details/resume vault is off and keyless by default (503
    # saved_details_unavailable); give it the same local-broker key its own tests use.
    vault = override_settings(ACCOUNT_SAVED_DETAILS_ENABLED=True, ACCOUNT_PII_KEY_BROKER="local",
                              ACCOUNT_PII_MASTER_KEY=Fernet.generate_key().decode(),
                              ACCOUNT_PII_MASTER_KEY_PREVIOUS="")
    with enabled_encryption(), vault, seed_context(transactional=True):
        operation = getattr(request.node, "callspec", None)
        owner = operation.params["operation"].view_key if operation and "operation" in operation.params else ""
        yield seeded_world(active_event=owner.startswith("apps.events.mentoring."),
                           admission_owner=owner.startswith("apps.events.hackathons.views_application."))


@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("method,status,action", [
    ("POST", 201, "event.programme.sponsor_created"),
    ("PATCH", 200, "event.programme.sponsor_updated"),
    ("DELETE", 204, "event.programme.sponsor_deleted"),
])
def test_sponsor_command_replay_and_changed_intent(factory_case_world, transport, method, status, action):
    from types import SimpleNamespace
    from uuid import uuid4

    from django.urls import reverse

    from apps.audit.models import AuditLog
    from apps.events.contributions.sponsor_workflow import sponsors_for
    from apps.events.models import EventCommandReceipt
    from tests.census.adapters.d02_construction_keys import construction_keys
    from tests.census.adapters.d02_contribution_world import contributions
    from tests.census.adapters.d02_telemetry import for_request
    from tests.census.effects_census_D02 import effects
    from tests.census.guard_census_D07 import no_domain_writes
    from tests.census.inventory_census_D07 import answer

    world = factory_case_world
    event = world.objects["event"]
    bindings = {"pk": event.pk}
    route = "events-programme-admin-sponsors-list"
    version = 0
    if method != "POST":
        route = "events-programme-admin-sponsors-detail"
        with construction_keys(world.space):
            contributions(SimpleNamespace(name=route, callback=None), world)
        sponsor = world.objects["sponsor"]
        bindings["sponsor_id"] = sponsor.pk
        version = sponsor.version
    operation_id = uuid4()
    path = reverse(route, kwargs=bindings)
    client = world.clients[transport]
    receipts = EventCommandReceipt.objects.filter(event=event, actor=world.actor, operation_uuid=operation_id)
    audit = AuditLog.objects.filter(makerspace=world.space, actor=world.actor, action=action, meta__event_id=event.pk)
    before_audits = set(audit.values_list("pk", flat=True))
    new_audits = audit.exclude(pk__in=before_audits)
    sponsors = sponsors_for(event)

    def send(*, changed=False):
        if method == "DELETE":
            return client.delete(f"{path}?expected_version={version + changed}",
                                 HTTP_IDEMPOTENCY_KEY=str(operation_id))
        label = "D02 different sponsor" if changed else "D02 reviewed sponsor"
        body = {"expected_version": version, "operation_id": str(operation_id), "label": label}
        return getattr(client, method.lower())(path, body, format="json", HTTP_IDEMPOTENCY_KEY=str(operation_id))

    assert receipts.count() == new_audits.count() == 0
    if transport == "native":
        before = effects()
        for changed in (False, False, True):
            with no_domain_writes(route_name=route):
                response = send(changed=changed)
            assert answer(response) == (403, "permission_denied"), response.data
        assert receipts.count() == new_audits.count() == 0
        unchanged(before)
        return

    telemetry = for_request(world, path, None, method)
    first = telemetry.send(send)
    assert answer(first) == (status, None), first.data
    assert receipts.count() == new_audits.count() == 1
    receipt = receipts.get()
    if method == "DELETE":
        sponsor_id = bindings["sponsor_id"]
        assert first.data is None
        assert not sponsors.filter(pk=sponsor_id).exists()
        assert receipt.response_reference == {"id": sponsor_id}
    else:
        row = sponsors.get(label="D02 reviewed sponsor")
        sponsor_id = row.pk
        assert sponsor_id == bindings.get("sponsor_id", sponsor_id)
        assert (row.version, row.active) == (version + 1, True)
        assert first.data == {"id": sponsor_id, "event_id": event.pk, "version": version + 1,
                              "label": row.label, "active": True, "track_ids": []}
        assert receipt.response_reference == first.data
    assert new_audits.get().target_id == str(sponsor_id)
    before = effects(telemetry=telemetry)
    replay = telemetry.send(send)
    assert answer(replay) == (status, None) and replay.data == first.data
    conflict = telemetry.send(lambda: send(changed=True))
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert receipts.count() == new_audits.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_member_issue_report_replay_and_changed_description(factory_case_world, transport):
    from hashlib import sha256

    from django.urls import reverse

    from apps.audit.models import AuditLog
    from apps.maintenance.models import IssueReport
    from tests.census.adapters.d02_replay import prepare_replay
    from tests.census.adapters.d02_telemetry import for_request
    from tests.census.adapters.d09_mounts import member_booking
    from tests.census.inventory_census_D07 import answer
    from tests.modules.test_switch_matrix_objects_rest_support import switch

    world = factory_case_world
    booking = member_booking(world)
    feature = "bookings.issue_reporting"
    switch(world.space, feature, original=sorted(set(world.space.enabled_features) | {feature}))
    client = world.clients[transport]
    if transport == "native":
        client.credentials(**{name: value for name, value in client._credentials.items()
                              if name != "HTTP_X_MAKERSPACE_ID"})
    path = reverse("member-issues")
    report = prepare_replay(world, path, transport=transport, values={
        "makerspace_id": world.space.pk, "booking_id": booking.pk,
        "title": "Door latch sticks", "description": "The latch needs adjusting.", "photos": [],
    })
    grant = report.prepared.world.native_grant
    report.telemetry = for_request(world, path, grant, selected=False)
    changed = report.changed({"description": "The latch needs replacement."})
    key = report.headers["HTTP_IDEMPOTENCY_KEY"]
    audit = AuditLog.objects.filter(makerspace=world.space, actor=world.actor, action="issue.reported",
                                    meta__report_operation=sha256(key.encode()).hexdigest())
    issued = IssueReport.objects.filter(makerspace=world.space, reporter=world.actor, booking=booking)
    assert issued.count() == audit.count() == 0

    first = report.send()
    assert answer(first) == (201, None), first.data
    issue = issued.get()
    assert (issue.room_id, issue.source, issue.state) == (booking.space_id, "booking", "reported")
    assert first.data == {"id": issue.pk, "state": "reported"}
    assert audit.get().target_id == str(issue.pk)

    before = report.effects()
    replay = report.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert issued.count() == audit.count() == 1
    unchanged(before)


def _prepare_replay(operation, world, transport, monkeypatch):
    if operation.bare_name != CLAIM_REVIEW:
        return prepare(operation, world, transport)

    from apps.event_reimbursements.claim_models import ReimbursementClaim
    from apps.event_reimbursements.serializers_finance import ClaimDecisionCommand, ClaimRecommendationCommand
    from tests.census.adapters import d02_variants
    from tests.census.adapters.d02_family_hooks import values_override

    constructor = d02_variants.constructor

    def decision(schema, world, options, values, operation):
        # The role census selects recommend to exercise reviewer authority. D02 seeds a submitted claim for decide.
        assert schema is ClaimRecommendationCommand
        bindings = options["context"]["view"].kwargs
        # The recommendation schema filtered out the decision-only facts during preparation.
        decision_values = values_override(operation, ClaimDecisionCommand(**options), world, bindings)
        # The decide workflow checks the pool held by this claim's award.
        decision_values["expected_pool_version"] = ReimbursementClaim.objects.filter(
            pk=bindings["claim_id"], event_id=bindings["pk"], event__makerspace=world.space,
        ).values_list("award__pool__version", flat=True).get()
        return constructor(ClaimDecisionCommand, world, options, {**values, **decision_values}, operation)

    with monkeypatch.context() as patch:
        patch.setattr(d02_variants, "constructor", decision)
        return prepare(operation, world, transport)


@pytest.mark.parametrize("operation", OPERATIONS, ids=lambda op: op.key)
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("attempt", ["same", "changed"])
def test_uncovered_operation_replay_and_changed_intent(
        operation, transport, attempt, factory_case_world, record_property, monkeypatch):
    # Preparation MUST precede oracle lookup: every missing mount exercises the
    # one factory; gaps cannot hide behind an untouched parallel implementation.
    request = _prepare_replay(operation, factory_case_world, transport, monkeypatch)
    record_property("D02_input_classification", request.input_kind)
    if request.input_kind == "bodyless":
        from tests.census.adapters.d02_bodyless import assert_replay, reason_for
        assert request.body == {}
        if reason_for(operation) is None:
            raise UnsupportedAdapter(f"{operation.key}: no-input classification retains its D02 replay obligation")
        record_property("D02_changed_body_NA_reason", reason_for(operation))
        assert_replay(request)
        return
    assert request.input_kind == "input"
    assert request.prepared.serializer.partial is False
    assert request.prepared.serializer.is_valid() is True
    contract = receipt_contract(operation.view_key, operation.method)
    record_property("D02_replay_contract_source", contract.source)
    status = success_status(request)
    from tests.census.adapters.d02_keyed_intent import INTENTS, changed_intent, require_single_intent
    require_single_intent(request, contract)
    field = contract.changed_field
    if operation.view_key in INTENTS:
        different = request.changed(INTENTS[operation.view_key])
    elif field in request.body:
        try:
            different = request.changed({field: request.body[field] + 1})
        except UnsupportedAdapter:
            # A version already at the serializer's max_value: the other neighbour is
            # an equally changed intent under the same key (round 7).
            try:
                different = request.changed({field: request.body[field] - 1})
            except UnsupportedAdapter:
                # A creation-only version (min_value == max_value == 0) has no neighbour; another valid
                # writable field under the same key is the changed intent (still one full serializer pass).
                different = changed_intent(request, contract)
    else:
        different = changed_intent(request, contract)
    if operation.name == "member-saved-resume-create":
        assert set(request.body) == set(different.body) == {"filename", "bytes", "mime"}
        assert request.headers["HTTP_IDEMPOTENCY_KEY"] == different.headers["HTTP_IDEMPOTENCY_KEY"]
    # Header-keyed writers carry the documented Idempotency-Key as their operation identity.
    operation_id = request.body.get("operation_id") or request.headers.get("HTTP_IDEMPOTENCY_KEY")
    if operation_id is None:
        raise UnsupportedAdapter(f"{operation.key}: no top-level receipt operation identity")
    receipts = contract.receipts(operation_id)
    assert receipts.count() == 0
    from apps.accounts.programme_route_catalog import SPONSOR_MANAGEMENT
    if transport == "native" and operation.bare_name in SPONSOR_MANAGEMENT:
        from tests.census.effects_census_D02 import effects
        from tests.census.guard_census_D07 import no_domain_writes
        from tests.census.inventory_census_D07 import answer

        # Native scope admission rejects this route before recording activity.
        request.telemetry = different.telemetry = None
        record_property("D02_transport_admission", "permission_denied")
        retry = request if attempt == "same" else different
        before = effects()
        for probe in (request, retry):
            with no_domain_writes(route_name=operation.bare_name):
                refused = probe.send()
            assert answer(refused) == (403, "permission_denied"), refused.data
            assert receipts.count() == 0
            unchanged(before)
        return
    from tests.census.adapters.d07_payout_native import native_session_refused
    if native_session_refused(operation, transport):
        from tests.census.adapters.d07_payout_native import REFUSAL
        from tests.census.guard_census_D07 import no_domain_writes
        from tests.census.inventory_census_D07 import answer

        record_property("D02_transport_admission", "full_session_required")
        with no_domain_writes(route_name=operation.bare_name):
            first = request.send()
        assert answer(first) == REFUSAL, first.data
        assert receipts.count() == 0
        before = request.effects()
        retry = request if attempt == "same" else different
        with no_domain_writes(route_name=operation.bare_name):
            refused = retry.send()
        assert answer(refused) == REFUSAL, refused.data
        assert receipts.count() == 0
        unchanged(before)
        return
    first = request.send()
    data = getattr(first, "data", None)
    assert (first.status_code, data.get("code") if isinstance(data, dict) else None) == (status, None), data
    assert receipts.count() == 1
    contract.assert_result(receipts.get(), first.data, status, factory_case_world)
    if operation.bare_name == CLAIM_REVIEW:
        from apps.audit.models import AuditLog

        assert AuditLog.objects.filter(makerspace=factory_case_world.space, actor=factory_case_world.actor,
            action="event.reimbursement.claim_decided", target_id=str(factory_case_world.objects["claim"].pk)).count() == 1
    before = request.effects()
    if attempt == "same":
        from tests.census.adapters.d02_event_results import SAME_REPLAY_REFUSALS
        replay = request.send()
        expected = SAME_REPLAY_REFUSALS.get(operation.view_key, (status, None))
        data = getattr(replay, "data", None)
        assert (replay.status_code, data.get("code") if isinstance(data, dict) else None) == expected, data
        if expected == (status, None):
            from tests.census.adapters.d02_presign import assert_same_replay
            assert_same_replay(first.data, data)
    else:
        refused = different.send()
        from tests.census.adapters.d02_event_results import changed_refusal
        expected = changed_refusal(operation, request, different, (contract.conflict_status, contract.conflict_code))
        assert (refused.status_code, refused.data.get("code")) == expected
    assert receipts.count() == 1
    unchanged(before)


def test_every_uncovered_live_contract_has_both_factory_transports():
    from tests.census.registry_census_D02 import EXEMPTIONS, PROOFS
    from tests.census.routes_census_D02 import mounted

    expected = {row.key for row in mounted()} - set(PROOFS) - set(EXEMPTIONS)
    assert {contract_key(op) for op in OPERATIONS} == expected


def test_shared_factory_has_one_unambiguous_person_for_owner_foreign_keys(factory_case_world):
    from apps.accounts.models import User
    from apps.accounts.staff_identity import has_staff_role
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.adapters.d07_models import local_row

    world = factory_case_world
    assert {row.pk for row in world.objects.values() if isinstance(row, User)} == {world.actor.pk}
    assert local_row(User, world).pk == world.actor.pk
    assert world.objects["registration"].member_id == world.actor.pk
    assert has_staff_role(world.actor, world.space.pk) is True
    assert list(MakerspaceMembership.objects.filter(user=world.actor, makerspace=world.space).values_list(
        "track", "status")) == [("community", "active")]
