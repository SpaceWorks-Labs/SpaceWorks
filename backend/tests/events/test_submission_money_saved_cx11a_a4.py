"""A4 entry-fee debt and account-owned saved résumé copy use the real HTTP boundaries."""
from hashlib import sha256
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.apps import apps

from apps.accounts.saved_details.workflow import change_detail
from tests.events.checkin_helpers import make_member
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.events.test_submission_commands_cx11a_a4 import submission_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
P = "events-programme-member-"


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.entry_fees", "events.paid_teams",
                                 "charges.enabled", "charges.events", "payments", "membership"])
def test_entry_fee_records_exact_unclaimed_debt_and_charge_projection_tracks_switches(native, key):
    space, _, _, rows = submission_world(native)
    event, project = rows["event"], rows["submission"]
    apps.get_model("events", "HackathonProgrammeOptions").objects.create(event=event, entry_fee="12.50", team_fee="4.00")
    # Deliberately no online rail: the command still records an owed amount.
    disable(space, "payments") if key != "payments" else None
    client = member_client(rows["membership"].user, native)
    peer = member_client(make_member(space, username="a4-money-peer"), native)
    args = {"makerspace_id": space.pk, "pk": event.pk, "team_id": rows["team"].pk}
    name, read_name = P + "teams-entry-fee", P + "teams-charges"
    result = exact(send(client, name, args))
    payment = apps.get_model("payments", "Payment").objects.get(pk=result["payment_id"])
    from decimal import Decimal
    assert (payment.member_id, payment.subject_type, payment.subject_id, payment.amount, payment.status, payment.provider) == (
        rows["membership"].user_id, "submission_fee", project.pk, Decimal("12.50"), "pending", "unclaimed")
    frozen = payment.pricing_snapshot
    assert (payment.currency, frozen["domain"], frozen["mode"], frozen["currency"], frozen["total"],
            frozen["subtotal"], frozen["discount_total"]) == ("usd", "events", "paid", "usd", "12.50", "12.50", "0")
    assert len(frozen["lines"]) == 1
    line = frozen["lines"][0]
    assert {key: line[key] for key in ("component", "subject_type", "quantity", "unit_amount", "gross",
        "discount", "net", "source", "target", "cap_applied", "detail")} == {
        "component": "entry_fee", "subject_type": "submission_fee", "quantity": "1", "unit_amount": "12.50",
        "gross": "12.50", "discount": "0", "net": "12.50", "source": "event_programme_options",
        "target": {"id": project.pk, "type": "project", "label": "Project entry fee"}, "cap_applied": False, "detail": {}}
    assert (frozen["discount"], frozen["promo"], frozen["waiver"]) == (None, None, None)
    audit(space, "event.submission.fee_raised", payment)
    data = exact(send(client, read_name, args, method="get"))
    assert data["entry_fee"]["payment_id"] == payment.pk and data["entry_fee"]["required"] is True
    assert data["team_charge"]["required"] is True
    def outsider():
        for name_, method in ((name, "post"), (read_name, "get")):
            with no_domain_writes():
                exact(send(peer, name_, args, method=method), 404, "not_found")  # 481/494/520
    outsider()
    before = domain_snapshot()
    field, original = disable(space, key)
    with no_domain_writes():
        result = send(client, name, args)
        if key in {"events.paid_teams", "payments"}:
            assert exact(result)["payment_id"] == payment.pk
        elif key == "membership":
            exact(result, 403, "membership_required")
        else:
            exact(result, 404, "not_found")
        response = send(client, read_name, args, method="get")
        if key in {"events", "events.hackathons"}:
            exact(response, 404, "not_found")
        else:
            data = exact(response)
            assert data["entry_fee"]["payment_id"] == payment.pk  # retained debt never disappears
            assert data["entry_fee"]["required"] is (key not in {"events.entry_fees", "charges.enabled", "charges.events"})
            assert data["team_charge"]["required"] is (key not in {"events.paid_teams", "charges.enabled", "charges.events"})
    outsider()
    assert domain_snapshot() == before
    restore(space, field, original)
    assert exact(send(client, name, args))["payment_id"] == payment.pk
    assert exact(send(client, read_name, args, method="get"))["entry_fee"]["required"] is True
    audit(space, "event.submission.fee_raised", payment)
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "membership"])
def test_from_saved_creates_independent_participant_copy_and_receipt_is_refused_off(native, key, settings):
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
    space, _, _, rows = submission_world(native)
    user, data = rows["membership"].user, b"%PDF-A4 saved resume"
    source = apps.get_model("accounts", "MemberSavedAsset").objects.create(user=user,
        object_key="account/a4-resume", staging_key="staging/account/a4-resume", verification_key="verify/account/a4-resume",
        size_bytes=len(data), sha256=sha256(data).hexdigest(), state="ready", scan_status="clean")
    change_detail(user.pk, "resume", {"operation_id": uuid4(), "expected_version": 0,
        "value": {"asset_id": source.pk, "sha256": source.sha256}, "save_consent": True})
    client = member_client(user, native)
    peer = member_client(make_member(space, username="a4-copy-peer"), native)
    args, name = {"makerspace_id": space.pk, "pk": rows["event"].pk}, P + "participant-resume-from-saved"
    body, operation = {"saved_asset_id": source.pk, "saved_detail_version": 1}, str(uuid4())
    copied = exact(send(client, name, args, body, operation=operation), 202)
    asset = apps.get_model("events", "HackathonParticipantAsset").objects.get(pk=copied["asset_id"])
    assert (asset.state, asset.member_id, asset.declared_bytes) == ("copying", user.pk, len(data))
    assert asset.object_key != source.object_key
    assert (asset.work.saved_asset_id, asset.work.saved_detail_version) == (source.pk, 1)
    audit(space, "event.asset_reserved", asset)
    def outsider():
        with no_domain_writes():
            exact(send(peer, name, args, body, operation=operation), 404, "not_found")  # 481/494/520
    def restored():
        assert exact(send(client, name, args, body, operation=operation), 202)["asset_id"] == asset.pk
        assert type(asset).objects.filter(event=rows["event"], member=user).count() == 1
        audit(space, "event.asset_reserved", asset)
    off_restore(space, key, [lambda fresh: send(client, name, args, body, operation=operation, fresh=fresh)],
                off=(403, "membership_required") if key == "membership" else (404, "not_found"),
                outsider=outsider, restored=restored)
