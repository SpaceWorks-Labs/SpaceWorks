"""Round 33 lane C, shard 02 (decisions 627, 760, 1016): payments - admission deadline, reminder horizon, refund bands, onboarding TTL, sample invoice FY.

A persisted New York world (``mk_world``); every rule is proven on the REAL function with the money rows built the way the payment tests build them.

* ``admission_access.admission_payment_queryset``  the applicant still sees the admission charge while ``MembershipRequest.expires_at > now`` (strict)
* ``reminders.discover_payments``                   a pending charge is announced iff ``due_at <`` the LOCAL midnight ``lead + 1`` days after the local today (strict), independent ``zoneinfo`` oracle
* ``refund_policy.assess`` / ``services_refund_cases.open_due_case``  the band comes from WHOLE minutes (floor) before the event start: ``>= full`` full, ``>= partial`` partial percent, else none
* ``connect.create_onboarding``                     the OAuth state expires 10 ELAPSED minutes after the call
* ``tax_preview.preview``                            the sample number carries the financial year of the space's LOCAL today
"""
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world
from tests.census.round11_r14_05_census_D04 import _awaiting
from tests.census.round11_r5_world_census_D04 import freeze, liveness, tenants
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
FULL, PARTIAL = 48 * 60, 24 * 60


def _admitted(tenant, value):
    from apps.makerspaces.models import MembershipRequest
    request = _awaiting(tenant, value)
    MembershipRequest.objects.filter(pk=request.pk).update(approved_at=value - DAY)  # the chain needs an approved request
    return MembershipRequest.objects.get(pk=request.pk)


def _admission(invoke, tenant, at, row):
    return invoke(row.user, tenant.space.pk)


def discover_payments(invoke, case, patch):
    from apps.payments import reminders
    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from tests.census.round11_r33c_09_census_D04 import subject_request
    patch.setattr(reminders, "_eligible", lambda space: True)  # the billing.reminders switch is not under test
    world = mk_world(case)
    own = tenants(world)[0]
    lead = -min(reminders._days(world.space))
    now = case.bounds[0] + timedelta(hours=12)  # local noon of the scenario day
    horizon = datetime.combine(now.astimezone(NY).date() + (lead + 1) * DAY, time(0), tzinfo=NY).astimezone(UTC)
    for due, announced in ((horizon - EDGE, True), (horizon, False)):
        request = subject_request(world, uuid4().hex[:4])  # a real request of this space, its applicant an active account
        payment = create_payment(makerspace=world.space, subject_type="membership_request", subject_id=request.pk, member=request.user,
                                 amount=Decimal("10"), currency="usd", created_by=world.actor, due_at=due)
        found = {subject.subject for subject in invoke(world.space, now, 1000, "America/New_York")}
        assert (str(payment.pk) in found) is announced, (case.name, due, announced)
        Payment.objects.filter(pk=payment.pk).update(status="paid_offline")  # settled rows leave the sweep, so the next probe is isolated


def _refund_world(case, world):
    from apps.events.models import Event, EventRegistration
    from apps.payments.models import MakerspacePaymentSettings, Payment, RefundPolicy
    settings_row = MakerspacePaymentSettings.for_makerspace(world.space)
    if settings_row.pk is None:
        settings_row.save()
    MakerspacePaymentSettings.objects.filter(pk=settings_row.pk).update(default_currency="usd")
    RefundPolicy.objects.create(makerspace=world.space, area="events", full_before_minutes=FULL, partial_before_minutes=PARTIAL,
                                partial_percent=50, cancellation_fee=Decimal("0.00"))
    starts = case.bounds[1]

    def payment():
        event = Event.objects.create(makerspace=world.space, title="Census " + uuid4().hex[:6], starts_at=starts, ends_at=starts + timedelta(hours=2),
                                     is_public=True, status="published", payment_amount="20.00")
        reg = EventRegistration.objects.create(event=event, member=world.member, name="Attendee", email=world.member.email, phone="+919999999999",
                                               status="registered")
        return Payment.objects.create(makerspace=world.space, member=world.member, created_by=world.member, subject_type="event_registration",
                                      subject_id=reg.pk, amount=Decimal("20.00"), currency="usd", status="paid_offline", subject_label="Census")
    return starts, payment



def _probes(starts):
    """(cancelled_at, band, due): the minute count is FLOORED, so one microsecond inside a minute drops a whole one."""
    return ((starts - timedelta(minutes=FULL), "full", "20.00"), (starts - timedelta(minutes=FULL) + EDGE, "partial", "10.00"),
            (starts - timedelta(minutes=PARTIAL), "partial", "10.00"), (starts - timedelta(minutes=PARTIAL) + EDGE, "none", "0.00"))


def assess(invoke, case, patch):
    world = mk_world(case)
    starts, payment = _refund_world(case, world)
    for at, band, due in _probes(starts):
        got, snapshot = invoke(payment(), reason_code="registration_cancelled", cancelled_at=at)
        assert (snapshot["rule"], snapshot["band"], got) == ("policy", band, Decimal(due)), (case.name, at, snapshot, got)


def open_due(invoke, case, patch):
    from apps.payments.models import RefundCase
    world = mk_world(case)
    starts, payment = _refund_world(case, world)
    for at, band, due in _probes(starts):
        row = payment()
        freeze(patch, at)
        opened = invoke(row, reason_code="registration_cancelled", actor=world.actor)
        if band == "none":
            assert opened is None and not RefundCase.objects.filter(payment=row).exists(), (case.name, at)
        else:
            assert opened.due_amount == Decimal(due) and opened.policy_snapshot["band"] == band, (case.name, at, opened and opened.policy_snapshot)


def onboarding(invoke, case, patch):
    from django.conf import settings
    from apps.payments import connect
    from apps.payments.models import StripeConnectOAuthState
    world = mk_world(case)
    patch.setattr(connect.PlatformStripeConnectSettings, "load", classmethod(lambda cls: NS(is_configured=True, stripe_connect_client_id="ca_census")))
    patch.setattr(settings, "STRIPE_CONNECT_REDIRECT_URI", "https://example.test/connect/callback", raising=False)
    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        freeze(patch, at)
        before = set(StripeConnectOAuthState.objects.filter(makerspace=world.space).values_list("pk", flat=True))
        url = invoke(world.space, world.actor)
        assert url.startswith(connect.STRIPE_AUTHORIZE_URL), (case.name, url)
        created = StripeConnectOAuthState.objects.filter(makerspace=world.space).exclude(pk__in=before).get()
        assert created.expires_at == at + timedelta(minutes=10), (case.name, at, created.expires_at)


def sample_invoice(invoke, case, patch):
    from apps.makerspaces import local_time
    from apps.makerspaces.models import Makerspace
    from apps.payments.models import MakerspaceTaxSettings
    world = mk_world(case)
    end = case.bounds[1]
    month = end.astimezone(NY).month  # the financial year starts on the first of the month the boundary opens
    Makerspace.objects.filter(pk=world.space.pk).update(financial_year_start_month=month)
    space = Makerspace.objects.get(pk=world.space.pk)
    saved = MakerspaceTaxSettings(makerspace=space, mode="single", rate_bps=500, tax_name="VAT", invoice_prefix="INV")
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        today = at.astimezone(NY).date()
        year = today.year if today.month >= month else today.year - 1
        short = f"{year % 100:02d}" if month == 1 else f"{year % 100:02d}-{(year + 1) % 100:02d}"
        result = invoke(space, saved, {"amount": Decimal("100"), "currency": "usd"})
        assert result["sample_number"] == f"INV{short}/0001", (case.name, at, result["sample_number"], short)


_A, _D, _R, _O, _C, _T = (key("payments.admission_access", "admission_payment_queryset"), key("payments.reminders", "discover_payments"),
                          key("payments.refund_policy", "assess"), key("payments.services_refund_cases", "open_due_case"),
                          key("payments.connect", "create_onboarding"), key("payments.tax_preview", "preview"))
CASES = {
    _A: liveness(_A, ((_admitted, "live_gt", ZERO),), _admission, scoped=False, expect=lambda row: row.admission_payment_id),
    _D: callable_case(_D, discover_payments), _R: callable_case(_R, assess), _O: callable_case(_O, open_due),
    _C: callable_case(_C, onboarding), _T: callable_case(_T, sample_invoice),
}
DATABASE_CASES = set(CASES)
