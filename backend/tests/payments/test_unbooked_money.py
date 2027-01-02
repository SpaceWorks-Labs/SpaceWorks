"""Money a provider reports that matches no payment, or a space that has moved away, reaches a person."""
from unittest import mock

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.payments.models import Payment
from tests.payments.test_webhook_during_a_move import (
    _closed_gate, _connect_debt, _debt, _open, _post_stripe, _razorpay_debt, _session, _stripe_event)

pytestmark = pytest.mark.django_db(transaction=True)


def _ledger():
    return list(Payment.objects.order_by("pk").values("pk", "status"))


def _entries(action="payment.money_unbooked"):
    return AuditLog.objects.filter(action=action)


def test_money_that_matches_no_payment_is_answered_and_told_once():
    space, _payment, _deliver = _debt("donation", "unbooked")
    url = reverse("stripe-webhook", args=[space.public_code])
    ledger = _ledger()
    notes = {"payment_id": "999999", "makerspace_id": str(space.pk)}
    event = _stripe_event("evt_gone", "checkout.session.completed", _session("cs_gone", notes))
    for _again in range(2):
        assert _post_stripe(url, event).status_code == 200
    entry = _entries().get()
    assert entry.makerspace_id == space.pk
    assert (entry.meta["provider"], entry.meta["kind"], entry.meta["reference"], entry.meta["amount_minor"],
            entry.meta["currency"]) == ("stripe", "paid", "pi_cs_gone", 1250, "usd")
    assert Notification.objects.filter(makerspace=space, event="payment.money_unbooked").count() == 1
    assert _ledger() == ledger


@pytest.mark.parametrize("kind, obj", [
    ("charge.refunded", {"id": "ch_1", "payment_intent": "pi_old", "amount_refunded": 500, "currency": "usd"}),
    ("charge.dispute.created", {"id": "dp_1", "payment_intent": "pi_old", "amount": 500, "currency": "usd"}),
])
def test_a_refund_or_dispute_of_an_unknown_payment_is_told(kind, obj):
    space, _payment, _deliver = _debt("donation", "unbooked-" + kind.split(".")[1])
    obj = {**obj, "metadata": {"payment_id": "999999"}}
    response = _post_stripe(reverse("stripe-webhook", args=[space.public_code]), _stripe_event("evt_r", kind, obj))
    assert response.status_code == 200
    assert _entries().count() == 1


def test_another_applications_money_and_a_second_report_of_a_known_payment_stay_quiet():
    space, payment, deliver = _debt("membership", "unbooked-quiet")
    url = reverse("stripe-webhook", args=[space.public_code])
    assert _post_stripe(url, _stripe_event("evt_other", "checkout.session.completed",
                                           _session("cs_other", {"order": "7"}))).status_code == 200
    # The intent of a checkout page, reported before the page itself: the payment holds the page's id.
    intent = {"id": "pi_early", "object": "payment_intent", "amount_received": 500, "currency": "usd",
              "metadata": {"payment_id": str(payment.pk), "makerspace_id": str(space.pk)}}
    assert _post_stripe(url, _stripe_event("evt_early", "payment_intent.succeeded", intent)).status_code == 200
    assert deliver().status_code == 200
    assert not _entries().exists()


def test_razorpay_money_that_matches_no_payment_is_told_once():
    space, _payment, deliver = _razorpay_debt("unbooked-rzp")
    notes = {"payment_id": "999999", "makerspace_id": str(space.pk)}
    for event_id in ("evt_a", "evt_b"):  # the delivery id is unsigned: the same body is one report
        assert deliver(event_id, order="order_gone", notes=notes).status_code == 200
    entry = _entries().get()
    assert (entry.meta["provider"], entry.meta["reference"]) == ("razorpay", "pay_order_gone")


def test_money_for_a_space_that_has_moved_is_refused_and_told_to_the_operator_once():
    space, payment, deliver = _debt("donation", "moved-away")
    _closed_gate(space, "migrated_out")
    for _again in range(2):
        assert not 200 <= deliver().status_code < 300
    entry = _entries("payment.money_for_moved_space").get()
    assert entry.makerspace_id is None
    assert entry.meta["space_code"] == space.public_code
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING


def test_a_moved_space_also_hears_of_razorpay_and_connect_money_once():
    for slug, debt in (("moved-rzp", _razorpay_debt), ("moved-connect", _connect_debt)):
        space, payment, deliver = debt(slug)
        _closed_gate(space, "migrated_out")
        for _again in range(2):
            assert not 200 <= deliver().status_code < 300
        assert _entries("payment.money_for_moved_space").filter(meta__space_code=space.public_code).count() == 1
        payment.refresh_from_db()
        assert payment.status == Payment.Status.PENDING


def test_an_unsigned_delivery_to_a_moved_space_tells_nobody():
    space, _payment, _deliver = _debt("donation", "moved-forged")
    _closed_gate(space, "migrated_out")
    event = _stripe_event("evt_forged", "checkout.session.completed", _session("cs_forged", {"payment_id": "1"}))
    url = reverse("stripe-webhook", args=[space.public_code])
    assert not 200 <= _post_stripe(url, event, "whsec_wrong").status_code < 300
    assert not _entries("payment.money_for_moved_space").exists()


def _succeeded(space, payment):
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_old")


def test_a_dispute_of_an_older_payment_without_our_ids_is_found_by_its_intent():
    from apps.payments.models import PaymentDispute

    space, payment, _deliver = _debt("donation", "older-dispute")
    _succeeded(space, payment)
    event = _stripe_event("evt_old_dp", "charge.dispute.created", {
        "id": "dp_old", "payment_intent": "pi_old", "status": "needs_response", "amount": 100,
        "currency": "inr", "metadata": {}})
    url = reverse("stripe-webhook", args=[space.public_code])
    assert _post_stripe(url, event).status_code == 200
    assert PaymentDispute.objects.filter(payment=payment).exists()
    assert not _entries("payment.money_unbooked").exists()


def _dispute(intent, event_id="evt_else", event_type="charge.dispute.created"):
    """As Stripe sends it: the dispute's own metadata is empty, whatever the payment carried."""
    return _stripe_event(event_id, event_type, {
        "id": "du_" + event_id, "charge": "ch_" + event_id, "payment_intent": intent, "metadata": {},
        "amount": 100, "currency": "inr", "status": "needs_response", "reason": "fraudulent"})


def _deliver_with_intent(space, event, answer):
    """``answer``: the intent's metadata, or an error Stripe raises."""
    kwargs = {"side_effect": answer} if isinstance(answer, Exception) else {"return_value": {"metadata": answer}}
    with mock.patch("apps.payments.unbooked_identify.retrieve_payment_intent", **kwargs) as read:
        url = reverse("stripe-webhook", args=[space.public_code])
        assert _post_stripe(url, event).status_code == 200
    return read


def _lines(caplog):
    return [r.getMessage() for r in caplog.records
            if r.name == "apps.payments.unbooked_money" and r.getMessage().startswith("payment_money_unmatched")]


def test_a_dispute_whose_intent_names_our_space_is_told():
    space, _payment, _deliver = _debt("donation", "dispute-ours")
    read = _deliver_with_intent(space, _dispute("pi_lost"), {"payment_id": "999999", "makerspace_id": str(space.pk)})
    assert read.call_args.args[1] == "pi_lost" and read.call_count == 1
    assert _entries().get().meta["kind"] == "disputed"
    assert Notification.objects.filter(makerspace=space, event="payment.money_unbooked").count() == 1


def test_a_dispute_that_cannot_be_read_is_told():
    space, _payment, _deliver = _debt("donation", "dispute-unreadable")
    _deliver_with_intent(space, _dispute("pi_lost"), TimeoutError())
    assert _entries().count() == 1


@pytest.mark.parametrize("event_type,obj,answer", [
    ("charge.refunded", {"id": "ch_x", "payment_intent": "pi_elsewhere", "amount_refunded": 100}, {}),
    ("charge.refunded", {"id": "ch_x", "payment_intent": "pi_elsewhere", "amount_refunded": 100}, TimeoutError()),
    ("charge.dispute.created", {"id": "dp_x", "payment_intent": "pi_elsewhere", "amount": 100}, {}),
])
def test_money_probably_from_another_system_leaves_a_log_line_and_no_notice(event_type, obj, answer, caplog):
    space, _payment, _deliver = _debt("donation", "shared-account")
    before = Notification.objects.count()
    event = _stripe_event("evt_else", event_type, {**obj, "currency": "inr", "metadata": {}})
    with caplog.at_level("WARNING", logger="apps.payments.unbooked_money"):
        _deliver_with_intent(space, event, answer)
    lines = _lines(caplog)
    assert len(lines) == 1 and "evt_else" in lines[0] and "pi_elsewhere" in lines[0]
    assert Notification.objects.count() == before
    assert not _entries().exists()


def test_an_event_that_names_another_space_here_is_left_to_that_space(caplog):
    from tests.audit_mac_helpers import make_space

    space, _payment, _deliver = _debt("donation", "shared-two")
    other = make_space("shared-other")
    _keys(space, "pk_one_account")
    _keys(other, "pk_one_account")
    notes = {"payment_id": "999999", "makerspace_id": str(other.pk)}
    event = _stripe_event("evt_theirs", "charge.refunded", {
        "id": "ch_t", "payment_intent": "pi_theirs", "amount_refunded": 100, "currency": "inr", "metadata": notes})
    with caplog.at_level("WARNING", logger="apps.payments.unbooked_money"):
        url = reverse("stripe-webhook", args=[space.public_code])
        assert _post_stripe(url, event).status_code == 200
    assert len(_lines(caplog)) == 1 and not _entries().exists()


def test_the_operators_mail_goes_through_the_outbox():
    from apps.payments.unbooked_money import _tell_operator

    with mock.patch("apps.backup.operator_notice.notify_superadmins") as send:
        _tell_operator("t", "b")
    assert send.call_args.kwargs["queued"] is True


def test_a_dispute_of_money_held_here_that_the_ledger_cannot_take_is_told():
    space, payment, _deliver = _debt("donation", "second-capture")
    # Booked under another account type than this webhook serves, so the ledger lookup misses it.
    Payment.objects.filter(pk=payment.pk).update(
        status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_held",
        stripe_provider=Payment.StripeProvider.CONNECT, stripe_connected_account_id="acct_x")
    event = _stripe_event("evt_held", "charge.dispute.created", {
        "id": "dp_h", "payment_intent": "pi_held", "amount": 100, "currency": "inr", "metadata": {}})
    url = reverse("stripe-webhook", args=[space.public_code])
    assert _post_stripe(url, event).status_code == 200
    assert _entries("payment.money_unbooked").count() == 1


def test_a_moved_spaces_connect_money_that_matches_nothing_is_told_to_the_operator_once():
    space, payment, _deliver = _connect_debt("moved-nomatch")
    account = "acct_MovedNoMatch1"
    from apps.payments.models import MakerspacePaymentSettings

    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"connect_account_id": account})
    _closed_gate(space, "migrated_out")
    notes = {"payment_id": str(payment.pk), "makerspace_id": str(space.pk)}
    event = _stripe_event("evt_nm", "checkout.session.completed", _session("cs_unmatched", notes), account=account)
    for _again in range(2):
        response = _post_stripe(reverse("stripe-connect-webhook"), event, "whsec_connect")
        assert not 200 <= response.status_code < 300
    assert _entries("payment.money_for_moved_space").count() == 1


def _keys(space, publishable):
    from apps.payments.models import MakerspacePaymentSettings

    MakerspacePaymentSettings.objects.update_or_create(
        makerspace=space, defaults={"stripe_publishable_key": publishable})


def test_a_space_number_that_is_another_space_with_another_account_here_is_told():
    from tests.audit_mac_helpers import make_space

    space, _payment, _deliver = _debt("donation", "moved-number")
    other = make_space("number-taken")
    _keys(space, "pk_mine")
    _keys(other, "pk_theirs")
    event = _stripe_event("evt_old_number", "charge.refunded", {
        "id": "ch_n", "payment_intent": "pi_before_move", "amount_refunded": 100, "currency": "inr",
        "metadata": {"payment_id": "999999", "makerspace_id": str(other.pk)}})
    assert _post_stripe(reverse("stripe-webhook", args=[space.public_code]), event).status_code == 200
    assert _entries().get().makerspace_id == space.pk


def _frozen_dispute(slug):
    """A Connect dispute of an unknown payment, for a space paused for a move."""
    from apps.payments.models import MakerspacePaymentSettings

    space, _payment, _deliver = _connect_debt(slug)
    account = "acct_" + slug.replace("-", "")
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"connect_account_id": account})
    event = _stripe_event("evt_" + slug, "charge.dispute.created", {
        "id": "du_f", "payment_intent": "pi_frozen", "amount": 100, "currency": "usd", "metadata": {}},
        account=account)
    return space, _closed_gate(space), lambda: _post_stripe(
        reverse("stripe-connect-webhook"), event, "whsec_connect")


def test_a_dispute_during_the_pause_is_refused_and_told_when_it_comes_again():
    space, gate, deliver = _frozen_dispute("frozen-dispute")
    with mock.patch("apps.payments.unbooked_identify.retrieve_payment_intent", side_effect=TimeoutError()) as read:
        assert not 200 <= deliver().status_code < 300
        assert not read.called and not _entries().exists()
        _open(gate)
        assert deliver().status_code == 200
    assert _entries().get().makerspace_id == space.pk


def test_a_pause_that_begins_after_the_answer_still_reaches_the_operator():
    from apps.payments.unbooked_identify import identify

    space, _gate, _deliver = _frozen_dispute("frozen-later")
    facts = {"kind": "disputed", "event_id": "evt_later", "reference": "pi_later", "amount_minor": 100,
             "currency": "usd", "once": "evt_later", "intent": "pi_later", "account": ""}
    with mock.patch("apps.payments.unbooked_money._tell_operator") as operator:
        identify(space.pk, facts, read=False)
    assert _entries().get().makerspace_id is None
    assert operator.call_args.args[1].startswith(space.name + ": ")


@pytest.mark.parametrize("slug, answer, told", [
    ("gone-ours", "ours", 1), ("gone-unreadable", TimeoutError(), 1), ("gone-foreign", {}, 0),
])
def test_a_moved_spaces_connect_dispute_without_our_ids_is_looked_up_and_told_once(slug, answer, told, caplog):
    space, gate, deliver = _frozen_dispute(slug)
    type(gate).objects.filter(pk=gate.pk).update(state="migrated_out")
    if answer == "ours":
        answer = {"payment_id": "999999", "makerspace_id": str(space.pk)}
    stand_in = {"side_effect": answer} if isinstance(answer, Exception) else {"return_value": {"metadata": answer}}
    with mock.patch("apps.payments.unbooked_identify.retrieve_payment_intent", **stand_in), \
            caplog.at_level("WARNING", logger="apps.payments.unbooked_money"):
        for _again in range(2):
            assert not 200 <= deliver().status_code < 300
    assert _entries("payment.money_for_moved_space").count() == told
    assert not _entries().exists()
    assert bool(_lines(caplog)) is (told == 0)
