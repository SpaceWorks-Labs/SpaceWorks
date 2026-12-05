"""Round 33 lane C, shard 03 (decisions 627, 760, 1016): donations - tax-exemption validity, pledge periods and sponsor perks by the space's LOCAL day.

The world is the donation one of ``tests/l18_local`` (a space with ``finance.*`` switched on, a manager and a payer), moved to New York. Gifts, pledges and
perks are real rows; periods are raised through ``create_gift`` -> ``create_payment`` by the real ``raise_period``.

* ``tax_receipts.clean_request`` / ``tax_receipts.freeze`` / ``views_public.DonationPageView.get``  an exemption is live on the LOCAL date, both ends INCLUSIVE:
  ``valid_until = D`` is live at ``end - 1us`` and gone at ``end`` (the next local day); ``valid_from = D + 1`` the other way round
* ``pledges.create_pledge``   a pledge never starts before the local today (``max(starts_on, today)``)
* ``pledges.raise_period``    nothing is raised while ``next_due_on > today``; on the day the period is raised and the next due date moves one calendar month (clamped at month end)
* ``reports_sponsors._perk_rows``  a perk is ``due`` through its local due day and ``overdue`` the day after (``days_overdue`` counts local days)
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from rest_framework.test import APIRequestFactory

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _space(case):
    from apps.makerspaces.models import Makerspace
    from tests.l18_local.helpers import setup
    space, manager, donor = setup("r33c-" + uuid4().hex[:10], "finance.recurring_donations", "finance.sponsors", "finance.tax_exempt_receipts")
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    return Makerspace.objects.get(pk=space.pk), manager, donor


def _exemption(space, valid_from="", valid_until=""):
    from apps.payments.models import DonationSettings
    DonationSettings.objects.update_or_create(makerspace=space, defaults={"is_nonprofit": True, "tax_exemptions": [
        {"scheme": "us_501c3", "number": "TEST-CHARITY", "valid_from": valid_from, "valid_until": valid_until}]})


def _windows(case):
    """(valid_from, valid_until, live at end-1us, live at end): the inclusive local-day ends."""
    day = case.date
    return (("", day.isoformat(), True, False), ((day + DAY).isoformat(), "", False, True))


def clean_request(invoke, case, patch):
    from apps.payments.donations import tax_receipts
    space, _manager, _donor = _space(case)
    end = case.bounds[1]
    for valid_from, valid_until, *live in _windows(case):
        _exemption(space, valid_from, valid_until)
        for at, ok in zip((end - EDGE, end), live, strict=True):
            freeze(patch, at)
            try:
                got = invoke(space, {"wants_tax_receipt": True, "donor_address": "1 Main St"})
            except tax_receipts.DonationRefused as refusal:
                assert "tax_receipts_unavailable" in str(refusal), (case.name, at, refusal)
                got = None
            assert (got == (True, "", "1 Main St")) is ok, (case.name, valid_from, valid_until, at, got)


def freeze_receipt(invoke, case, patch):
    from apps.payments.models import Donation
    space, manager, donor = _space(case)
    end = case.bounds[1]
    for valid_from, valid_until, *live in _windows(case):
        _exemption(space, valid_from, valid_until)
        for at, ok in zip((end - EDGE, end), live, strict=True):
            gift = Donation.objects.create(makerspace=space, donor=donor, donor_name="Giver", amount=Decimal("10"), currency="usd", created_by=manager,
                                           wants_tax_receipt=True, status="paid", paid_at=at)
            freeze(patch, at)
            receipt = invoke(gift)
            assert (receipt is not None) is ok, (case.name, valid_from, valid_until, at, receipt)
            if ok:
                assert receipt["received_on"] == (case.date if at < end else case.date + DAY).isoformat(), (case.name, receipt["received_on"])


def donation_page(invoke, case, patch):
    from apps.payments.donations.views_public import DonationPageView
    space, _manager, _donor = _space(case)
    end = case.bounds[1]
    for valid_from, valid_until, *live in _windows(case):
        _exemption(space, valid_from, valid_until)
        for at, ok in zip((end - EDGE, end), live, strict=True):
            freeze(patch, at)
            response = DonationPageView.as_view()(APIRequestFactory().get("/"), makerspace_slug=space.slug)
            assert response.status_code == 200, (case.name, at, response.status_code)
            assert response.data["tax_receipts_available"] is ok, (case.name, valid_from, valid_until, at, response.data["tax_receipts_available"])


def _donor(donor):
    from apps.payments.donations.identity import Donor
    return Donor(account=donor, name="Giver", email=donor.email, actor=donor)


def create_pledge(invoke, case, patch):
    from apps.makerspaces import local_time
    space, _manager, donor = _space(case)
    end = case.bounds[1]
    for at in (end - EDGE, end):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        today = case.date if at < end else case.date + DAY  # local today in New York
        for asked in (None, today - 5 * DAY, today + 3 * DAY):
            pledge = invoke(space, _donor(donor), amount=Decimal("200"), interval="monthly", starts_on=asked)
            expected = max(asked or today, today)
            assert (pledge.starts_on, pledge.next_due_on) == (expected, expected), (case.name, at, asked, pledge.starts_on)


def _plus_month(day):
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def raise_period(invoke, case, patch):
    from apps.payments.models import Donation, DonationPledge
    space, manager, donor = _space(case)
    day = case.date
    pledge = DonationPledge.objects.create(makerspace=space, donor=donor, donor_name="Giver", donor_email=donor.email, amount=Decimal("200"), currency="usd",
                                           interval="monthly", starts_on=day, next_due_on=day, created_by=donor)
    assert invoke(DonationPledge.objects.get(pk=pledge.pk), day - DAY) is None, (case.name, "before the due day")
    assert not Donation.objects.filter(pledge=pledge).exists()
    gift = invoke(DonationPledge.objects.get(pk=pledge.pk), day)
    assert gift is not None and gift.period_start == day, (case.name, gift)
    assert DonationPledge.objects.get(pk=pledge.pk).next_due_on == _plus_month(day), (case.name, day)
    assert invoke(DonationPledge.objects.get(pk=pledge.pk), day) is None, (case.name, "same day again")


def perk_rows(invoke, case, patch):
    from apps.makerspaces import local_time
    from apps.payments.models import Sponsor, SponsorPerk
    space, manager, _donor = _space(case)
    sponsor = Sponsor.objects.create(makerspace=space, name="Acme " + uuid4().hex[:6], created_by=manager)
    perk = SponsorPerk.objects.create(makerspace=space, sponsor=sponsor, description="Logo", due_on=case.date)
    end = case.bounds[1]
    for at, state, overdue in ((end - EDGE, "due", 0), (end, "overdue", 1), (end + EDGE, "overdue", 1)):
        freeze(patch, at)
        freeze_module(patch, local_time, at)
        rows = {row["perk_id"]: row for row in invoke(space, None)}
        assert (rows[perk.pk]["state"], rows[perk.pk]["days_overdue"]) == (state, overdue), (case.name, at, rows[perk.pk])


def _k(module, name):
    return key("payments.donations." + module, name)


CASES = {_k(module, name): callable_case(_k(module, name), fn) for module, name, fn in (
    ("tax_receipts", "clean_request", clean_request), ("tax_receipts", "freeze", freeze_receipt),
    ("views_public", "DonationPageView.get", donation_page), ("pledges", "create_pledge", create_pledge),
    ("pledges", "raise_period", raise_period), ("reports_sponsors", "_perk_rows", perk_rows),
)}
DATABASE_CASES = set(CASES)
