"""Lot E, shard 01: payment limits that need no database. Stand-ins replace only the rows and collaborators; the
limit itself is evaluated by the real function."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)


def period(case, patch):
    from apps.payments.donations.period import period_bounds
    both = {"from": case.day, "to": case.day}
    yield (case.space(), both), {}, case.bounds, None
    yield (case.space(), {}), {}, (None, None), None
    assert period_bounds(case.space(), {"from": case.day}) == (case.bounds[0], None), case.name


def filtered(case, patch):
    seen = []

    class Rows:
        def annotate(self, **kwargs):
            assert set(kwargs) == {"counted_at"}
            return self

        def filter(self, **kwargs):
            seen.append(kwargs)
            return self

    def pick(_result):
        got = list(seen)
        seen.clear()
        return got

    start, end = case.bounds
    yield (Rows(), case.space(), {"from": case.day, "to": case.day}), {}, \
        [{"counted_at__gte": start}, {"counted_at__lt": end}], pick


def campaign_status(case, patch):
    from apps.payments.donations import reports
    patch.setattr(reports, "_status", lambda obj, now: (obj, now))
    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        freeze(patch, at)
        yield (None, "campaign"), {}, ("campaign", at), None


def file_refusal(case, patch):
    from apps.payments.event_payouts import downloads
    end, expired = case.bounds[1], ("asset_expired", 410)
    purpose = next(iter(downloads.PURPOSES))

    def row(expires_at, expired_at=None):
        return NS(purpose=purpose, state="ready", expired_at=expired_at, expires_at=expires_at,
                  scan_status="clean", actual_bytes=1, expected_bytes=1, sha256="0" * 64)

    for now, wanted in ((end - EDGE, None), (end, expired), (end + EDGE, expired)):
        yield (row(end),), {"held": False, "now": now}, wanted, None
        yield (row(end),), {"held": True, "now": now}, None, None
    yield (row(None),), {"held": False, "now": end}, None, None
    yield (row(end + DAY, expired_at=end),), {"held": True, "now": end}, expired, None


def file_projection(case, patch):
    from apps.payments.event_payouts import downloads, eligibility_workflow
    end = case.bounds[1]
    row = NS(pk=1, generation=1, canonical_mime="application/pdf", declared_mime="", actual_bytes=1, expected_bytes=1,
             sha256="0" * 64, state="ready", scan_status="clean", expired_at=None, expires_at=end,
             purpose=next(iter(downloads.PURPOSES)))
    patch.setattr(eligibility_workflow, "retention_held", lambda obligation: False)
    patch.setattr(downloads, "held_for", lambda row, obligation_held=None: obligation_held)
    obligation = NS(attachments=NS(order_by=lambda *_: [row]))
    for at, wanted in ((end - EDGE, ["download"]), (end, []), (end + EDGE, [])):
        freeze(patch, at)
        yield (obligation,), {}, wanted, lambda result: result[0]["allowed_actions"]


def payee_purge(case, patch):
    from apps.payments.event_payouts import eligibility_workflow
    end, active = case.bounds[1], "payee_retention_active"
    patch.setattr(eligibility_workflow, "retention_held", lambda obligation: False)
    paid = NS(state="open", approved_minor=100)
    old = NS(state="superseded", purge_due_at=end, entries=NS(exists=lambda: False))
    for now, wanted in ((end - EDGE, active), (end, None), (end + EDGE, None)):
        yield (paid,), {"row": old, "now": now, "effective_paid": 100}, wanted, None
    never = NS(state="superseded", purge_due_at=None, entries=NS(exists=lambda: False))
    yield (paid,), {"row": never, "now": end, "effective_paid": 100}, active, None


def payout_session(case, patch):
    from apps.payments.event_payouts import authority
    from apps.payments.event_payouts.errors import require  # noqa: F401 (the refusal it raises)
    for name, value in (("is_person", lambda actor: True), ("claim_context", lambda actor: None),
                        ("binding", lambda request: None), ("full_session", lambda request: True)):
        patch.setattr(authority, name, value)
    actor = NS(is_active=True, access_status="active", must_change_password=False)
    limit = int(case.bounds[1].timestamp())
    request = NS(user=actor, auth={"exp": limit}, api_client=None, person_credential=None)
    for at, live in ((case.bounds[1] - EDGE, True), (case.bounds[1], False), (case.bounds[1] + EDGE, False)):
        freeze(patch, at)

        def outcome():
            try:
                authority.require_payout_session(request)
            except Exception as exc:  # noqa: BLE001 - the typed refusal
                return "session_expired" in f"{getattr(exc, 'code', '')} {getattr(exc, 'detail', '')} {exc!r}"
            return False

        assert outcome() is (not live), (case.name, at)
        if live:
            yield (request,), {}, actor, None


def reminder_step(case, patch):
    from apps.payments import reminders
    end = case.bounds[1]
    due = end - 2 * HOUR  # 22:00 local: the due day ends two hours later
    patch.setattr(reminders, "_days", lambda space: [0])
    patch.setattr(reminders, "_steps", lambda space, payment: (due, [0]))
    space = case.space()
    # The only step of a ladder does not expire.
    for now, wanted in ((due - EDGE, None), (due, (0, due, 0)), (end + 30 * DAY, (0, due, 0))):
        yield (space, None, now), {}, wanted, None
    patch.setattr(reminders, "_days", lambda space: [0, 3])
    patch.setattr(reminders, "_steps", lambda space, payment: (due, [0, 3 * 86400]))
    # A step that is not the last lasts its own local day.
    for now, wanted in ((end - EDGE, (0, due, 0)), (end, None), (end + EDGE, None)):
        yield (space, None, now), {}, wanted, None


def page_age(case, patch):
    from apps.payments.models import Payment
    end = case.bounds[1]
    page = NS(provider=Payment.Provider.STRIPE, stripe_checkout_session_id="cs_1")
    for opened, wanted in ((end - DAY - EDGE, True), (end - DAY, False), (end - DAY + EDGE, False)):
        yield (page, opened), {"now": end}, wanted, None
    freeze(patch, end)
    yield (page, end - DAY - EDGE), {}, True, None
    other = NS(provider=Payment.Provider.RAZORPAY, stripe_checkout_session_id="")
    yield (other, end - 3 * DAY), {"now": end}, False, None


def late_refund(case, patch):
    from datetime import timedelta
    from apps.payments.gateway_poll import REFUND_POLL_FOR
    assert REFUND_POLL_FOR == timedelta(days=30)  # the length itself: a changed number fails
    from apps.payments.gateway_poll import REFUND_POLL_FOR
    from apps.payments.models import Refund
    seen = {}

    def filtering(**kwargs):
        seen.clear()
        seen.update(kwargs)
        return NS(exists=lambda: True)

    patch.setattr(Refund, "objects", NS(filter=filtering))
    payment = NS(pk=7)
    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        freeze(patch, at)
        yield (payment,), {}, {"payment": payment, "status": Refund.Status.PENDING,
                               "created_at__lt": at - REFUND_POLL_FOR}, lambda _result: dict(seen)


def sent_refund(case, patch):
    from apps.payments import refund_dispatch_lookup as lookup
    from apps.payments import services_refunds
    end, window = case.bounds[1], timedelta(hours=24)
    patch.setattr(lookup, "look_up_sent_refund", lambda refund, **kwargs: (True, None))
    calls = []
    patch.setattr(lookup, "_back_off", lambda refund, actor, now, reason, **marks: calls.append((reason, marks)))
    patch.setattr(services_refunds, "settle_refund", lambda refund, **kwargs: NS(status="failed"))
    status = services_refunds.Refund.Status

    def refund(first, last, seen_missing=None):
        return NS(pk=1, first_sent_at=first, created_at=first, last_sent_at=last, not_found_at=seen_missing,
                  status=status.PENDING, refresh_from_db=lambda: None)

    def outcome(result):
        got, marks = result, list(calls)
        calls.clear()
        assert all(reason == "provider_key_window_elapsed" for reason, _ in marks), marks
        return "resend" if got is None else "released" if got[1] else ("noted" if marks[0][1] else "waits")

    hour = timedelta(hours=1)
    # Nothing is sent again once the window since the first send has passed.
    for first, wanted in ((end - window + EDGE, "resend"), (end - window, "noted"), (end - window - EDGE, "noted")):
        yield (refund(first, first),), {"actor": None, "now": end, "window": window}, wanted, outcome
    # The window since the LAST send keeps the money reserved.
    yield (refund(end - 2 * window, end - window + EDGE),), {"actor": None, "now": end, "window": window}, "waits", outcome
    # Released only an hour after it was first seen missing.
    for seen_missing, wanted in ((end - hour + EDGE, "waits"), (end - hour, "released"), (end - hour - EDGE, "released")):
        yield (refund(end - 2 * window, end - window, seen_missing),), {"actor": None, "now": end, "window": window}, \
            wanted, outcome


CASES = register((
    ("payments.donations.period", "period_bounds", period),
    ("payments.donations.period", "in_period", filtered),
    ("payments.donations.serializers_staff", "CampaignSerializer.get_status", campaign_status),
    ("payments.event_payouts.downloads", "refusal", file_refusal),
    ("payments.event_payouts.downloads", "projection", file_projection),
    ("payments.event_payouts.payee_workflow", "purge_refusal", payee_purge),
    ("payments.event_payouts.authority", "require_payout_session", payout_session),
    ("payments.reminders", "_due_now", reminder_step),
    ("payments.terminal_rail_poll", "closed_by_time", page_age),
    ("payments.notifications_l5", "_refund_is_late", late_refund),
    ("payments.refund_dispatch_lookup", "follow_sent_refund", sent_refund),
))
