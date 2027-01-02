"""Session-only prize money refuses native credentials before revealing switch state (224c/517)."""
from contextlib import ExitStack, contextmanager, nullcontext
from decimal import Decimal
from functools import partial
from uuid import uuid4

import pytest
from django.apps import apps
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@contextmanager
def encryption_on(settings):
    from tests.encryption.conftest import enabled_encryption
    with enabled_encryption(), ExitStack() as preparation:
        settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
        settings.ACCOUNT_PII_KEY_BROKER = "local"
        settings.ACCOUNT_PII_MASTER_KEY = settings.PII_MASTER_KEY
        settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
        yield preparation


@pytest.fixture(autouse=True)
def encrypted_pii(transactional_db, settings):
    with encryption_on(settings) as preparation:
        yield preparation


def pytest_generate_tests(metafunc):
    # Each switch/phase gets transactional_db setup and teardown, not a view wrapper.
    switches = {
        "test_money_refusal_order_is_preserved_on_off_and_restored": 1,
        "test_prize_claim_capability_refuses_before_command_receipt_and_restores_verify": 3,
        "test_claim_reveal_refusal_orders_session_before_its_own_capability": 2,
    }
    if metafunc.function.__name__ in switches:
        cases = [(index, phase) for index in range(switches[metafunc.function.__name__])
                 for phase in ("on", "off", "restored")]
        metafunc.parametrize("_prize_http_case", cases, indirect=True,
                             ids=[f"switch-{index}-{phase}" for index, phase in cases])


@pytest.fixture(autouse=True)
def _prize_http_case(request, monkeypatch, encrypted_pii):
    monkeypatch.setattr(request.module, "http_cycle",
                        partial(http_cycle, case=request.param, preparation=encrypted_pii))


def http_cycle(space, client, key, name, kwargs, *, case, preparation, method="get", body=None,
               on=(200, None), off=(404, "feature_disabled"), inspect=None,
               foreign=None, foreign_pair=(404, "not_found"), extra_switches=()):
    """Commit real HTTP commands; isolate each switch/phase with pytest teardown.

    Keep successful effects, including append-only audits/receipts, for off/replay
    checks. Never undo them with SQL or put an atomic block around a request.
    """
    from apps.events.credentials import preparation as credentials

    preparation.close()  # Fixture custody is for seeding; requests prepare their own.
    assert credentials._held.get() is None
    switched, refusal = ((key, off), *extra_switches)[case[0]]
    phase = case[1]
    url = reverse(name, kwargs=kwargs)

    def send(as_client=client, data=body):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert credentials._held.get() is None
        cache.clear()
        headers = {"HTTP_IDEMPOTENCY_KEY": str(data["operation_id"])} if data and "operation_id" in data else {}
        if method == "get":
            response = as_client.get(url, data or {}, **headers)
        else:
            response = getattr(as_client, method)(url, data or {}, format="json", **headers)
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert credentials._held.get() is None
        return response

    def admitted():
        before = domain_snapshot()
        with no_domain_writes() if on[0] >= 400 else nullcontext():
            response = send()
        assert response_pair(response) == on, (name, switched, getattr(response, "data", None))
        if inspect:
            inspect(response)
        if method == "get" or on[0] >= 400:
            assert domain_snapshot() == before
        return response

    def outsider():
        before = domain_snapshot()
        if foreign is not None:
            with no_domain_writes():
                denied = send(foreign)
            assert response_pair(denied) == foreign_pair, (name, switched, getattr(denied, "data", None))
        assert domain_snapshot() == before

    first = admitted()
    outsider()
    if phase == "on":
        return
    before = domain_snapshot()
    field, original = disable(space, switched)
    try:
        attempts = [body]
        if body and "operation_id" in body:
            attempts.append({**body, "operation_id": str(uuid4())})
        for attempt in attempts:
            with no_domain_writes():
                response = send(data=attempt)
            assert response_pair(response) == refusal, (name, switched, getattr(response, "data", None))
            assert domain_snapshot() == before
        outsider()
    finally:
        restore(space, field, original)
    assert domain_snapshot() == before
    if phase == "restored":
        again = admitted()
        assert again.data == first.data
        if name.endswith("prize-claim-verify"):
            assert domain_snapshot() == before  # Receipt replay does not verify twice.
        outsider()


def prepared_world(native, preparation):
    """Real prize fixtures prepare custody before programme rows or commands."""
    from apps.encryption.account_services import account_key_context, prepare_account_key
    from apps.encryption.crypto import is_envelope
    from apps.encryption.preparation import prepare_tenants
    from apps.encryption.tenant_preparation import prepare_tenant_key, tenant_key_context
    from tests.accounts.account_factories import make_staff
    from tests.accounts.superadmin_parity_helpers import bearer
    from tests.events.checkin_helpers import make_event, make_member
    from tests.events.programme.mentoring.helpers import led_team
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for

    space, other = [live_space(slug, MODULE_KEYS) for slug in ("cx11a-retained", "cx11a-foreign")]
    actor = make_staff(space, username="cx11a-manager", access_status="active")
    foreign_actor = make_staff(other, username="cx11a-foreign-manager", access_status="active")
    member = make_member(space, username="cx11a-borrower")
    for user in (actor, foreign_actor, member):
        preparation.enter_context(account_key_context(prepare_account_key(user.pk)))
    event = make_event(space)
    config = apps.get_model("events", "HackathonConfig").objects.create(
        event=event, enabled=True, attendance_required=False)
    apps.get_model("events", "HackathonCocRevision").objects.create(
        event=event, revision=config.coc_revision, body="Retained code of conduct")
    # Seed encrypted rows under real custody; the local HTTP helper closes it.
    preparation.enter_context(prepare_tenants([space.pk, other.pk]))
    for tenant in (space, other):
        preparation.enter_context(tenant_key_context(prepare_tenant_key(tenant.pk, create=False)))
    team = led_team(event, member, "Retained team")
    submission = apps.get_model("events", "HackathonSubmission").objects.create(
        event=event, team=team, title="Retained submission")
    snapshot = apps.get_model("events", "SubmissionSnapshot").objects.create(
        submission=submission, sequence=1, submitted_by=member, sealed_member_ids=[member.pk],
        project={"title": "Retained snapshot", "description": "Retained description", "public_requested": True},
        content_sha256="a" * 64)
    submission.current_snapshot, submission.state, submission.triage = snapshot, "submitted", "eligible"
    submission.save(update_fields=["current_snapshot", "state", "triage"])
    role = apps.get_model("events", "EventRoleAssignment").objects.create(
        event=event, makerspace=space, member=actor, role="mentor", state="approved", approved_by=actor)
    # Assert real envelopes rather than letting dual-read hide a plaintext fixture.
    assert is_envelope(type(snapshot).objects.values_list("project", flat=True).get(pk=snapshot.pk))
    prize = apps.get_model("events", "HackathonPrize").objects.create(event=event, name="Retained prize")
    membership = apps.get_model("makerspaces", "MakerspaceMembership").objects.get(makerspace=space, user=member)
    client, foreign = client_for(actor, space, native), client_for(foreign_actor, other, native)
    if not native:
        foreign = bearer(foreign_actor)
    foreign._a2_browser = not native
    return space, client, foreign, {"space": space, "event": event, "config": config, "team": team,
        "submission": submission, "snapshot": snapshot, "role": role, "membership": membership, "prize": prize}


def prize_world(native, preparation):
    space, client, foreign, rows = prepared_world(native, preparation)
    event, actor, prize = rows["event"], rows["role"].member, rows["prize"]
    prize.amount_per_winner = Decimal("10")
    prize.save(update_fields=["amount_per_winner"])
    result = apps.get_model("events", "EventResultRevision").objects.create(event=event, version=1,
        algorithm_version="test-v1", aggregates={}, content_sha256="b" * 64, created_by=actor, finalized_at=timezone.now())
    award = apps.get_model("events", "EventAward").objects.create(result=result, prize=prize,
        prize_name=prize.name, submission_snapshot=rows["snapshot"], rank=1)
    announcement = apps.get_model("events", "ResultAnnouncement").objects.create(event=event,
        result=result, published_by=actor, published_at=timezone.now())
    apps.get_model("events", "ResultPublicationState").objects.create(event=event, current_announcement=announcement)
    share = apps.get_model("events", "HackathonPrizeShare").objects.create(event=event, makerspace=space,
        award=award, member=rows["membership"].user, amount=Decimal("10"), state="confirmed", proposed_by=actor)
    claim = apps.get_model("events", "HackathonPrizeClaim").objects.create(event=event, makerspace=space,
        share=share, country="IN", method="upi", submitted_at=timezone.now())
    # Keep an unpaid claim AND an actual ledger-backed payout in the same event.
    paid_prize = type(prize).objects.create(event=event, name="Retained paid prize", amount_per_winner=Decimal("10"))
    paid_award = type(award).objects.create(result=result, prize=paid_prize, prize_name=paid_prize.name,
        submission_snapshot=rows["snapshot"], rank=1)
    paid_share = type(share).objects.create(event=event, makerspace=space, award=paid_award,
        member=rows["membership"].user, amount=Decimal("10"), state="confirmed", proposed_by=actor)
    paid_claim = type(claim).objects.create(event=event, makerspace=space, share=paid_share, country="IN", method="upi",
        submitted_at=timezone.now(), verified_at=timezone.now(), verified_by=actor)
    from apps.events.judging.payouts import record_payout
    paid = record_payout(event.pk, actor=actor, data={"operation_id": str(uuid4()), "expected_version": 0,
        "award_id": paid_award.pk, "method": "bank_transfer", "reference": "CX11A-517",
        "paid_on": timezone.now().date().isoformat(), "tds_amount": "0"})
    rows.update(award=award, share=share, claim=claim, paid_payout=paid,
                paid_award=paid_award, paid_share=paid_share, paid_claim=paid_claim)
    claim.refresh_from_db()
    paid_claim.refresh_from_db()
    assert claim.cleared_at is None
    assert paid_claim.cleared_at is not None
    return space, client, foreign, rows


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("name", ["prize-payouts", "prize-claims", "prize-pool", "prize-outcomes", "prize-claim-reveal"])
@pytest.mark.parametrize("key", ["events", "events.prize_payouts"])
def test_money_refusal_order_is_preserved_on_off_and_restored(name, key, native, encrypted_pii):
    space, client, foreign, rows = prize_world(native, encrypted_pii)
    kwargs = {"pk": rows["event"].pk}
    body, method = {}, "get"
    if name.endswith("reveal"):
        kwargs["share_id"] = rows["share"].pk
        body, method = {"operation_id": str(uuid4()), "expected_version": 1, "reason_code": "pay_winner"}, "post"
    expected = (403, "full_session_required") if native else (200, None)
    def inspect(response):
        if native:
            assert response.data["code"] == "full_session_required"
        elif name == "prize-payouts":
            assert [row["id"] for row in response.data["results"]] == [rows["paid_payout"]["id"]]
            assert Decimal(str(response.data["results"][0]["amount"])) == Decimal("10")
        elif name == "prize-claims":
            actual = {(row["share_id"], row["award_id"], row["member_id"], row["state"])
                      for row in response.data["results"]}
            assert response.data["count"] == 2
            assert len(response.data["results"]) == 2
            assert actual == {
                (rows["share"].pk, rows["award"].pk, rows["share"].member_id, "submitted"),
                (rows["paid_share"].pk, rows["paid_award"].pk, rows["paid_share"].member_id, "not_given")}
        elif name == "prize-pool":
            assert Decimal(str(response.data["paid_gross"])) == Decimal("10")
        elif name == "prize-outcomes":
            assert response.data["results"] == []  # a payout is no outcome: nothing was handed over, forfeited or came back
        else:
            assert response.data["share_id"] == rows["share"].pk
    http_cycle(space, client, key, "events-programme-admin-" + name, kwargs, method=method, body=body,
        on=expected, off=(403, "full_session_required") if native else (
            (404, "module_disabled" if key == "events" else "feature_disabled") if name == "prize-claim-reveal"
            else (404, "not_found")),
        inspect=inspect, foreign=foreign, foreign_pair=(403, "permission_denied"))


@pytest.mark.parametrize("native", [False, True])
def test_prize_claim_capability_refuses_before_command_receipt_and_restores_verify(native, encrypted_pii):
    refused = (403, "full_session_required")  # decision 2471: a phone is refused before the switch or a receipt
    space, client, foreign, rows = prize_world(native, encrypted_pii)
    http_cycle(space, client, "events.prize_claims", "events-programme-admin-prize-claim-verify",
        {"pk": rows["event"].pk, "share_id": rows["share"].pk}, method="post",
        body={"operation_id": str(uuid4()), "expected_version": 1},
        on=refused if native else (200, None), off=refused if native else (404, "not_found"),
        foreign=foreign, foreign_pair=(403, "permission_denied"),
        extra_switches=tuple((key, refused if native else (404, "not_found")) for key in ("events", "events.prize_payouts")))


@pytest.mark.parametrize("native", [False, True])
def test_claim_reveal_refusal_orders_session_before_its_own_capability(native, encrypted_pii):
    space, client, foreign, rows = prize_world(native, encrypted_pii)
    http_cycle(space, client, "events.prize_claims", "events-programme-admin-prize-claim-reveal",
        {"pk": rows["event"].pk, "share_id": rows["share"].pk}, method="post",
        body={"operation_id": str(uuid4()), "expected_version": 1, "reason_code": "pay_winner"},
        on=(403, "full_session_required") if native else (200, None),
        off=(403, "full_session_required") if native else (404, "feature_disabled"),
        foreign=foreign, foreign_pair=(403, "permission_denied"),
        extra_switches=(("events", (403, "full_session_required") if native else (404, "module_disabled")),))
