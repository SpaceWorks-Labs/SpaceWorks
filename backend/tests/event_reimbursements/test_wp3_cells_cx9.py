"""CX9 WP3 event_reimbursements cells C1-C7: finite budget, replay, module gates, money and tenancy.

Decided outcomes (no response was observed to derive them):
- an award reserves from a finite pool; amount == remaining is admitted and +1 is ``budget_exhausted`` with no write
  (``budget_math.Balance``); a replay of the same operation returns the first result and writes nothing again;
- a wrong ``expected_pool_version`` is ``stale_pool_version`` (409) before any write;
- ``events`` off is a 404 ``module_disabled`` naming ``events`` before any parse or write, data kept, restored on;
- support requests and awards reserve budget but never create a Payment or payout entry (reimbursement is not a charge);
- a person without finance/review standing in this event gets 404 on the admin surfaces, as does another tenant.
"""
import pytest

from apps.audit.models import AuditLog
from apps.event_reimbursements import award_workflow, claim_workflow
from apps.event_reimbursements.award_models import GrantAward
from apps.event_reimbursements.budget_models import BudgetEntry, BudgetReservation
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.event_reimbursements.request_models import GrantRequest
from apps.event_reimbursements.views_admin import ProgrammeView, RequestListView
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.event_payouts.errors import PayoutError
from apps.payments.event_payouts.payout_models import EventPayoutEntry
from apps.payments.event_payouts.validation import PayoutValidationError
from apps.payments.models import Payment
from tests.accounts.test_reauthentication import request as session_request
from tests.event_reimbursements.test_privacy import call
from .conftest import cmd
from .helpers import accepted, decision_data, requested, submitted

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_event_reimbursements]


def _award_data(world, grant, *, amount=10000, pool_version=None):
    world.pool.refresh_from_db()
    return cmd(grant.version, expected_award_version=None,
               expected_pool_version=world.pool.version if pool_version is None else pool_version,
               outcome="award", amount_minor=amount, currency="INR", reason_code="need_based")


def _decide(world, grant, data):
    return award_workflow.decide(request=world.finance, event_id=world.event.pk, request_id=grant.pk, data=data)


# --- C1 / C4: finite budget maximum and +1, replay, stale versions -----------------------------------------------

def test_c4_award_equal_to_the_remaining_budget_is_admitted_and_reserves_it_all(make_world):
    world = make_world(total=10000)
    grant = requested(world)
    _decide(world, grant, _award_data(world, grant))
    world.pool.refresh_from_db()
    assert (world.pool.reserved_minor, world.pool.committed_minor) == (10000, 0)
    assert world.pool.total_minor - world.pool.reserved_minor - world.pool.committed_minor == 0
    assert BudgetEntry.objects.filter(pool=world.pool, kind="reserve").count() == 1


def test_c1_c4_award_one_minor_unit_over_the_remaining_budget_is_budget_exhausted_with_no_write(make_world):
    world = make_world(total=9999)
    grant = requested(world)
    data = _award_data(world, grant)
    audits = AuditLog.objects.filter(makerspace=world.space).count()
    with pytest.raises(PayoutValidationError) as raised:
        _decide(world, grant, data)
    assert raised.value.code == "budget_exhausted"
    grant.refresh_from_db()
    world.pool.refresh_from_db()
    assert grant.state == "requested" and not GrantAward.objects.filter(request=grant).exists()
    assert (world.pool.reserved_minor, world.pool.committed_minor) == (0, 0)
    assert not BudgetEntry.objects.filter(pool=world.pool, kind="reserve").exists()
    assert AuditLog.objects.filter(makerspace=world.space).count() == audits


def test_c1_same_operation_replay_returns_the_first_result_and_reserves_and_audits_once(world):
    grant = requested(world)
    data = _award_data(world, grant)
    first = _decide(world, grant, data)
    audits = AuditLog.objects.filter(makerspace=world.space, action="event.reimbursement.request_decided").count()
    assert audits == 1
    assert _decide(world, grant, data) == first
    assert GrantAward.objects.filter(request=grant).count() == 1
    assert BudgetEntry.objects.filter(pool=world.pool, kind="reserve").count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="event.reimbursement.request_decided").count() == 1
    world.pool.refresh_from_db()
    assert world.pool.reserved_minor == 10000


def test_c1_stale_pool_version_is_refused_before_any_write(world):
    grant = requested(world)
    data = _award_data(world, grant, pool_version=world.pool.version + 1)
    with pytest.raises(PayoutError) as raised:
        _decide(world, grant, data)
    assert (raised.value.status_code, raised.value.detail["code"]) == (409, "stale_pool_version")
    assert not GrantAward.objects.filter(request=grant).exists()
    assert not BudgetReservation.objects.filter(pool=world.pool).exists()


# --- C2 / C3: module gates, retained data, independence from notifications ------------------------------------------

def test_c2_events_off_alone_refuses_every_programme_method_before_parse_and_restores_retained_data(world):
    def probe(method):
        req = session_request(world.manager)
        req.method = method
        return call(ProgrammeView, req, pk=world.event.pk)

    assert probe("GET").status_code == 200
    before = ReimbursementProgramme.objects.filter(pk=world.programme.pk).values().get()
    audits = AuditLog.objects.count()
    original = list(world.space.enabled_modules)
    world.space.enabled_modules = [key for key in original if key != "events"]
    world.space.save(update_fields=["enabled_modules"])
    for method in ("GET", "POST", "PATCH"):
        response = probe(method)
        assert (response.status_code, response.data["code"], response.data["module"]) == (404, "module_disabled", "events")
    assert ReimbursementProgramme.objects.filter(pk=world.programme.pk).values().get() == before
    assert AuditLog.objects.count() == audits
    world.space.enabled_modules = original
    world.space.save(update_fields=["enabled_modules"])
    assert probe("GET").status_code == 200
    assert ReimbursementProgramme.objects.filter(pk=world.programme.pk).values().get() == before


def test_c3_awards_work_with_notifications_off_and_still_tell_the_claimant_personally(world):
    # NOTIFICATIONS-AUDIT: the notifications module owns only the optional inbox; the personal
    # (addressed) notice to the claimant does not depend on it.
    assert "notifications" not in world.space.enabled_modules
    accepted(world)
    assert NotificationEnvelope.objects.filter(makerspace=world.space, recipient=world.owner,
                                               source_kind="event.reimbursement").exists()
    world.pool.refresh_from_db()
    assert world.pool.reserved_minor == 10000


# --- C5: reimbursement never moves money by itself ------------------------------------------------------------------

def test_c5_request_and_accepted_award_reserve_budget_but_create_no_payment_or_payout(world):
    accepted(world)
    assert not Payment.objects.filter(makerspace=world.space).exists()
    assert not EventPayoutEntry.objects.exists()
    world.pool.refresh_from_db()
    assert (world.pool.reserved_minor, world.pool.committed_minor) == (10000, 0)


# --- C6: finance decision is audited once, replays write nothing, evidence is immutable ----------------------------

def test_c6_claim_decision_replay_adds_no_audit_decision_or_commitment_and_keeps_the_receipt_hash(world, monkeypatch):
    claim, asset, line_id = submitted(world, monkeypatch)
    digest = asset.sha256
    data = decision_data(world, claim, line_id, 10000)
    first = claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data)
    audits = AuditLog.objects.filter(makerspace=world.space).count()
    decisions = claim.decisions.count()
    world.pool.refresh_from_db()
    counters = (world.pool.reserved_minor, world.pool.committed_minor, world.pool.version)
    assert claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data) == first
    claim.refresh_from_db()
    world.pool.refresh_from_db()
    asset.refresh_from_db()
    assert claim.decisions.count() == decisions == 1
    assert AuditLog.objects.filter(makerspace=world.space).count() == audits
    assert (world.pool.reserved_minor, world.pool.committed_minor, world.pool.version) == counters
    assert asset.sha256 == digest and asset.obligation_id is not None


# --- C7: tenancy and subject authority ------------------------------------------------------------------------------

@pytest.mark.parametrize("view", [ProgrammeView, RequestListView])
def test_c7_a_participant_without_finance_or_review_standing_gets_not_found_on_admin_surfaces(world, view):
    req = session_request(world.owner, surface="member")
    req.method = "GET"
    response = call(view, req, pk=world.event.pk)
    assert response.status_code == 404


@pytest.mark.parametrize("view", [ProgrammeView, RequestListView])
def test_c7_finance_of_another_space_is_concealed_and_nothing_changes(world, make_world, view):
    foreign = make_world()
    before = (list(GrantRequest.objects.order_by("pk").values()), AuditLog.objects.count())
    req = foreign.finance
    req.method = "GET"
    response = call(view, req, pk=world.event.pk)
    assert response.status_code == 404
    assert (list(GrantRequest.objects.order_by("pk").values()), AuditLog.objects.count()) == before
