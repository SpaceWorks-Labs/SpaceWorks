"""Round 33 lane C, shard 09 (decisions 627, 760, 1016): payments - charge due date, opening-balance year and GSTR-1 filing month by the space's LOCAL day.

A persisted New York world (``mk_world``); the two staff views are called routed with the staff client of the bookings tests, outside any ``cx_world`` (the HTTP guard refuses a held
source-gate lock). Opening balances are written by the real ``ledger_entries.set_opening_balance``. The clock is frozen at ``end - 1us`` and ``end`` (the next local midnight).

* ``services.create_payment``       with ``payment_terms_days = N`` the charge is due at the LOCAL midnight ``N`` days after the local today (independent ``zoneinfo`` oracle); the day flips at ``end``
* ``views_ledger.OpeningBalanceView.get``  with no ``fy`` the balances shown are those of the financial year of the LOCAL today (the year start flips with the local date)
* ``views_tax.Gstr1JsonView.get``   with no ``month`` the return covers the month BEFORE the local today (the file name carries it)
"""
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
GSTIN = "27AAPFU0939F1ZV"


def subject_request(world, tag=""):
    """A real membership request of the world's space (a charge's subject must belong to the charge's space); its owner is a fresh active account."""
    from apps.makerspaces.models import MembershipRequest
    from tests.census.round11_r8_world_census_D04 import new_user
    owner = new_user("r33c-sub" + tag)
    return MembershipRequest.objects.create(user=owner, makerspace=world.space, kind="request", state="awaiting_payment", admission_managed=True,
                                            expires_at=world.term.ends_at + 400 * DAY)


def _local_day(at):
    return at.astimezone(NY).date()


def create_payment(invoke, case, patch):
    from apps.payments.models import MakerspaceBillingSettings
    world = mk_world(case)
    terms = 5
    MakerspaceBillingSettings.objects.update_or_create(makerspace=world.space, defaults={"payment_terms_days": terms})
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        request = subject_request(world)
        payment = invoke(makerspace=world.space, subject_type="membership_request", subject_id=request.pk, member=request.user,
                         amount=Decimal("10"), currency="usd", created_by=world.actor)
        due = datetime.combine(_local_day(at) + terms * DAY, time(0), tzinfo=NY).astimezone(UTC)
        assert payment.due_at == due, (case.name, at, payment.due_at, due)


def opening_balance(invoke, case, patch):
    from django.urls import reverse
    from apps.makerspaces import local_time
    from apps.makerspaces.models import Makerspace
    from apps.payments import ledger_entries
    from tests.bookings.staff_grant_helpers import client_for
    world = mk_world(case)
    end = case.bounds[1]
    month = _local_day(end).month
    Makerspace.objects.filter(pk=world.space.pk).update(financial_year_start_month=month)
    space = Makerspace.objects.get(pk=world.space.pk)

    def year_start(day):
        return date(day.year if day.month >= month else day.year - 1, month, 1)
    for index, day in enumerate(sorted({_local_day(end - EDGE), _local_day(end)})):
        ledger_entries.set_opening_balance(actor=world.actor, makerspace=space, fy_start_date=day, currency="usd",
                                           cash_amount=Decimal(10 + index), bank_amount=Decimal("0"))
    client = client_for(world.actor)
    url = reverse("finance-opening-balances", kwargs={"makerspace_id": space.pk})
    for at in (end - EDGE, end):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        response = client.get(url)
        assert response.status_code == 200, (case.name, at, response.status_code, getattr(response, "data", None))
        assert [row["fy_start"] for row in response.data] == [year_start(_local_day(at)).isoformat()], (case.name, at, response.data)


def gstr1(invoke, case, patch):
    from django.urls import reverse
    from apps.makerspaces import local_time
    from apps.makerspaces.models import Makerspace
    from apps.payments.models import MakerspaceTaxSettings
    from tests.bookings.staff_grant_helpers import client_for
    world = mk_world(case)
    Makerspace.objects.filter(pk=world.space.pk).update(enabled_features=sorted(set(world.space.enabled_features) | {"billing.tax"}))
    MakerspaceTaxSettings.objects.update_or_create(makerspace=world.space, defaults={"mode": "gst_india", "gstin": GSTIN, "state_code": "27"})
    client = client_for(world.actor)
    url = reverse("billing-tax-gstr1-json", kwargs={"makerspace_id": world.space.pk})
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        response = client.get(url)
        assert response.status_code == 200, (case.name, at, response.status_code, getattr(response, "data", None))
        today = _local_day(at)
        year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        assert f"GSTR1_{GSTIN}_{month:02d}{year}.json" in response["Content-Disposition"], (case.name, at, response["Content-Disposition"])


_K = (("payments.services", "create_payment", create_payment), ("payments.views_ledger", "OpeningBalanceView.get", opening_balance),
      ("payments.views_tax", "Gstr1JsonView.get", gstr1))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(key(m, n) for m, n, _f in _K[1:])  # the two staff views are HTTP reads: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
