"""Exact switch, scope and transport contracts for D07 batches 17–19."""
from contextlib import ExitStack
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.audit.models import AuditLog
from apps.makerspaces import domain_verification
from apps.makerspaces.models import Makerspace
from apps.procurement.models import ToBuyItem
from tests.encryption.conftest import enabled_encryption
from tests.events.prize_world_cx11a_a2 import paid, prize
from tests.events.route_helpers_cx11a_a2 import command, model, send as send_prize
from tests.events.test_prize_switch_session_order_cx11a import prepared_world
from tests.fixed_roles.helpers import staff_account
from tests.inventory.qr_census_support_cx9_wp1r3c import qr_request, world as qr_world
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = pytest.mark.django_db
MISSING = 2147483647
NOT_FOUND = {"detail": "Not found.", "code": "not_found"}
DENIED = {"detail": "You do not have permission to perform this action.", "code": "permission_denied"}


@pytest.fixture
def prize_fixture(transactional_db, settings):
    with enabled_encryption(), ExitStack() as preparation:
        settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
        settings.ACCOUNT_PII_KEY_BROKER = "local"
        settings.ACCOUNT_PII_MASTER_KEY = settings.PII_MASTER_KEY
        settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
        yield prepared_world(False, preparation), preparation


@pytest.mark.parametrize("operation,key,status", [
    ("prize-payouts", "events.prize_payouts", 201),
    ("prize-payouts-reverse", "events.prize_payouts", 200),
    ("prize-split", "events.prize_claims", 200),
    ("peoples-choice-payouts", "events.peoples_choice", 201),
    ("prize-claim-reveal", "events.prize_claims", 200),
])
def test_prize_command_switch_precedes_staff_action(operation, key, status, prize_fixture):
    (space, manager, _, rows), preparation = prize_fixture
    event, recorder = rows["event"], rows["role"].member
    kwargs = {"pk": event.pk}
    payment = {"method": "bank_transfer", "reference": "D07 reviewed payout",
               "paid_on": timezone.localdate().isoformat(), "tds_amount": "0"}
    if operation == "peoples-choice-payouts":
        award = rows["prize"]
        award.amount_per_winner = 10
        award.save(update_fields=["amount_per_winner"])
        result = model("PeoplesChoiceResult").objects.create(
            event=event, prize=award, prize_name=award.name, total_votes=1,
            published_at=timezone.now(), published_by=recorder,
        )
        standing = model("PeoplesChoiceStanding").objects.create(
            result=result, submission_snapshot=rows["snapshot"], votes=1, rank=1, winner=True,
        )
        body = command(0, standing_id=standing.pk, **payment)
    else:
        award, share, claim = prize(rows, claim=True)
        if operation == "prize-payouts":
            body = command(0, award_id=award.pk, **payment)
        elif operation == "prize-payouts-reverse":
            kwargs["payout_id"] = paid(rows, award)["id"]
            body = command(0, reason="D07 correction")
        elif operation == "prize-split":
            kwargs["award_id"] = award.pk
            body = command(0, shares=[{"member_id": share.member_id, "amount": "10.00"}])
        else:
            kwargs["share_id"] = share.pk
            body = command(claim.version, reason_code="pay_winner")
    preparation.close()

    handover = staff_account(space, "d07-1472-prize-handover", "handover")
    local = client_for(handover, space, False)
    if operation == "prize-claim-reveal":
        native = client_for(handover, space, True)
        stale = client_for(handover, space, False)
        ReauthenticationSession.objects.filter(session_id=stale.handler._force_token["sid"]).update(
            auth_time=timezone.now() - timedelta(minutes=11),
        )

    for switch_key, kind in (("events", "module"), (key, "feature")):
        field, original = disable(space, switch_key)
        try:
            with no_domain_writes():
                denied = send_prize(local, "admin-" + operation, kwargs, body)
            code = f"{kind}_disabled"
            assert response_pair(denied) == (404, code)
            assert denied.json() == {"code": code, kind: switch_key,
                                     "detail": f"{switch_key} is turned off for this makerspace."}
            if operation == "prize-claim-reveal":
                with no_domain_writes():
                    for caller in (stale, manager):
                        response = send_prize(caller, "admin-" + operation, kwargs, body)
                        assert response_pair(response) == (404, code)
                        assert response.content == denied.content
                    # 224c/517: a native caller is refused by the session check before any switch state shows.
                    assert response_pair(send_prize(native, "admin-" + operation, kwargs, body)) == (
                        403, "full_session_required")
        finally:
            restore(space, field, original)

    with no_domain_writes():
        denied = send_prize(local, "admin-" + operation, kwargs, body)
        if operation == "prize-claim-reveal":
            assert response_pair(send_prize(native, "admin-" + operation, kwargs, body)) == (
                403, "full_session_required")
            assert response_pair(send_prize(stale, "admin-" + operation, kwargs, body)) == (
                403, "recent_reauth_required")
    assert response_pair(denied) == (403, "permission_denied")
    assert denied.json() == DENIED

    accepted = send_prize(manager, "admin-" + operation, kwargs, body)
    assert response_pair(accepted) == (status, None), accepted.data
    if operation == "prize-claim-reveal":
        assert accepted.json() == {"share_id": share.pk, "country": "IN", "method": "upi",
                                   "details": {"holder_name": "A2 winner", "upi_id": "winner@bank"},
                                   "pan": "ABCDE1234F"}
    elif operation == "prize-split":
        assert accepted.data["award_id"] == award.pk
        assert [(row["member_id"], row["state"]) for row in accepted.data["shares"]] == [
            (share.member_id, "confirmed")]
    else:
        payout = model("HackathonPrizePayout").objects.get(pk=accepted.data["id"])
        assert payout.recorded_by_id == recorder.pk
        if operation == "prize-payouts-reverse":
            assert (payout.kind, payout.reverses_id) == ("reversal", kwargs["payout_id"])
        elif operation == "peoples-choice-payouts":
            assert (payout.kind, payout.peoples_choice_standing_id) == ("payout", standing.pk)
        else:
            assert (payout.kind, payout.award_id) == ("payout", award.pk)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_verify_domain_accepts_its_makerspace_kwarg_and_refuses_foreign(native, monkeypatch, settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    settings.PLATFORM_ORIGIN_HOST = ""
    space = live_space("d07-1472-domain", MODULE_KEYS)
    foreign = live_space("d07-1472-domain-foreign", MODULE_KEYS)
    space.frontend_domain = "d07-1472.example"
    space.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
    space.save(update_fields=["frontend_domain", "frontend_domain_status"])
    actor = staff_account(space, "d07-1472-domain-manager", "space_manager")
    client = client_for(actor, space, native)
    headers = {} if native else {"HTTP_ORIGIN": f"https://{space.frontend_domain}"}
    monkeypatch.setattr(domain_verification, "_resolve_txt", lambda _name: [space.domain_verification_token])

    def verify(target):
        return client.post(reverse("makerspace-verify-domain", kwargs={"makerspace_id": target}),
                           {}, format="json", HTTP_HOST="localhost", **headers)

    with no_domain_writes():
        denied, missing = verify(foreign.pk), verify(MISSING)
    # The native path-tenant contract (test_report_export_module_first_1344): foreign and missing share one refusal.
    expected = ({"detail": "Account context does not match this makerspace.", "code": "permission_denied"}
                if native else NOT_FOUND)
    assert response_pair(denied) == response_pair(missing) == (403 if native else 404, expected["code"])
    assert denied.content == missing.content
    assert denied.json() == expected

    verified = verify(space.pk)
    assert response_pair(verified) == (200, None), verified.data
    space.refresh_from_db()
    assert parse_datetime(verified.data["verified_at"]) == space.domain_verified_at
    assert verified.data["status"] == "verified"
    assert verified.data["detail"] == "Domain verified."
    assert verified.data["token"] == space.domain_verification_token
    assert verified.data["expected_record"] == {"host": "_spaceworks-verify.d07-1472.example", "type": "TXT",
                                                "value": space.domain_verification_token}
    assert AuditLog.objects.filter(makerspace=space, actor=actor, action="makerspace.domain_verify_attempt").count() == 1


@pytest.mark.parametrize("name", ["qr-boxes", "qr-containers", "qr-tools", "qr-external-assign"])
def test_qr_assignment_switch_and_action_keep_outsider_and_missing_identical(name):
    space, _, _, product, target, qr = qr_world(False)
    other = live_space("d07-1472-qr-foreign", MODULE_KEYS)
    local = client_for(staff_account(space, "d07-1472-qr-handover", "handover"), space, False)
    outsider = client_for(staff_account(other, "d07-1472-qr-outsider", "space_manager"), other, False)
    _, url, body = qr_request((name, "POST"), space, product, target, qr)
    with no_domain_writes():
        denied = local.post(url, body, format="json")
        hidden = outsider.post(url, body, format="json")
        missing = outsider.post(url, {**body, "makerspace_id": MISSING}, format="json")
    assert response_pair(denied) == (403, "permission_denied")
    assert denied.json() == DENIED
    assert response_pair(hidden) == response_pair(missing) == (404, "not_found")
    assert hidden.content == missing.content
    assert hidden.json() == NOT_FOUND

    disable(space, "qr_management")
    with no_domain_writes():
        off = local.post(url, body, format="json")
    assert response_pair(off) == (404, "module_disabled")
    assert off.json() == {"code": "module_disabled", "module": "qr_management",
                          "detail": "qr_management is turned off for this makerspace."}


@pytest.mark.parametrize("method", ["get", "patch", "delete"])
def test_to_buy_detail_requires_its_stream_action_and_list_stays_filtered(method):
    space = live_space("d07-1472-to-buy", MODULE_KEYS)
    other = live_space("d07-1472-to-buy-foreign", MODULE_KEYS)
    item = ToBuyItem.objects.create(makerspace=space, kind=ToBuyItem.Kind.HARDWARE, name="Calipers", quantity=1)
    local = client_for(staff_account(space, "d07-1472-to-buy-handover", "handover"), space, False)
    outsider = client_for(staff_account(other, "d07-1472-to-buy-outsider", "space_manager"), other, False)

    def detail(client, pk):
        body = {"name": "Updated calipers"} if method == "patch" else {}
        return getattr(client, method)(reverse("procurement:to-buy-detail", args=[pk]), body, format="json")

    with no_domain_writes():
        denied = detail(local, item.pk)
        hidden, missing = detail(outsider, item.pk), detail(outsider, MISSING)
        listed = local.get(reverse("procurement:to-buy-list", args=[space.pk]))
    assert response_pair(denied) == (403, "permission_denied")
    assert denied.json() == DENIED
    assert response_pair(hidden) == response_pair(missing) == (404, "not_found")
    assert hidden.content == missing.content
    assert hidden.json() == NOT_FOUND
    # Handover holds no base procurement action under decision 593.
    assert response_pair(listed) == (403, "permission_denied")
    assert listed.json() == DENIED

    disable(space, "inventory.tobuy")
    with no_domain_writes():
        off = detail(local, item.pk)
    assert response_pair(off) == (404, "feature_disabled")
    assert off.json() == {"code": "feature_disabled", "feature": "inventory.tobuy",
                          "detail": "inventory.tobuy is turned off for this makerspace."}
