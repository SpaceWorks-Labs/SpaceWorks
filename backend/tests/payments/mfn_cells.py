"""MONEY-FINISH (decisions 733, 1204, 1215, 1233): the twenty donation/sponsor tenancy cells, each with a REAL home object.

``CELLS`` maps a cell name to ``Cell(method, body, ok, make)`` (the URL comes from ``ROUTE``, by name). ``make(w)`` builds the object the route addresses in
space ``w`` and returns its id, so the same builder gives the home object (space A) and a foreign one (space B). ``ok`` is the
exact answer the home manager gets, which is what makes "foreign == missing" a proof (rule 1215)."""
from collections import namedtuple
from types import SimpleNamespace

from django.test import TestCase
from django.utils import timezone

from apps.events.models import EventSponsor
from apps.payments.donations.models_sponsors import SponsorEventLink
from apps.payments.models import DonationPledge, Payment, Sponsor, SponsorPerk
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.l18_local.helpers import charge_for, client, gift, settle_offline, setup

Cell = namedtuple("Cell", "method body ok make")

NOBODY = 987654


def world(slug):
    """One space with every fundraising switch on, its manager, its donor and a staff member without the action."""
    space, manager, donor = setup(slug, "finance.sponsors", "finance.recurring_donations", "billing.offline_claims",
                                  "charges.donations")
    return SimpleNamespace(space=space, manager=manager, donor=donor, slug=slug, counter=[0],
                           desk=make_staff(space, username=f"{slug}-inv", role_slug="inventory_manager"))


def _n(w):
    w.counter[0] += 1
    return w.counter[0]


def _gift(w, amount=None):
    row, _ = gift(w.space, w.donor, amount=amount or str(100 + _n(w)))
    return row


def _received(w):
    row = _gift(w)
    with TestCase.captureOnCommitCallbacks(execute=True):  # the gift turns PAID in an on_commit hook
        settle_offline(w.manager, charge_for(row), reference=f"MFN-{w.slug}-{_n(w)}")
    row.refresh_from_db()
    return row.pk


def _claimed(w):
    row = _gift(w)
    response = client(w.donor).post(
        f"/api/v1/member/makerspaces/{w.space.pk}/payments/{charge_for(row).pk}/paid-claim",
        {"reference": f"UTR-MFN-{w.slug}-{_n(w)}", "paid_on": timezone.localdate().isoformat()}, format="json")
    assert response.status_code == 201, response.content
    return row.pk


def _post(w, tail, body):
    response = client(w.manager).post(f"/api/v1/admin/makerspace/{w.space.pk}{tail}", body, format="json")
    assert response.status_code == 201, response.content
    return response.json()["id"]


def _campaign(w):
    return _post(w, "/donations/campaigns", {"name": f"Roof {_n(w)}", "slug": f"roof-{_n(w)}"})


def _pledge(w):
    response = client(w.donor).post(f"/api/v1/public/{w.space.slug}/donations/pledges",
                                    {"amount": "200", "interval": "monthly"}, format="json")
    assert response.status_code == 201, response.content
    return DonationPledge.objects.get(pk=response.json()["id"]).pk


def _sponsor(w, **extra):
    return Sponsor.objects.create(makerspace=w.space, name=f"Acme {_n(w)}", created_by=w.manager, **extra).pk


def _archived(w):
    return _sponsor(w, archived_at=timezone.now())


def _tier(w):
    return _post(w, "/sponsors/tiers", {"name": f"Gold {_n(w)}", "rank": 1, "amount": "1000"})


def _perk(w):
    return SponsorPerk.objects.create(makerspace=w.space, sponsor_id=_sponsor(w), description="Banner").pk


def _charge(w, settled=False):
    sponsor = Sponsor.objects.get(pk=_sponsor(w))
    response = client(w.manager).post(f"/api/v1/admin/makerspace/{w.space.pk}/sponsors/{sponsor.pk}/charges",
                                      {"amount": "1000", "description": f"2026-{_n(w)}"}, format="json")
    assert response.status_code == 201, response.content
    if settled:
        settle_offline(w.manager, Payment.objects.get(subject_type="sponsorship", subject_id=response.json()["id"]),
                       reference=f"MFN-SP-{w.slug}-{_n(w)}")
    return response.json()["id"]


def _event_sponsor(w):
    event = make_event(w.space, f"Arena {_n(w)}")
    return EventSponsor.objects.create(event=event, makerspace=w.space, label=f"Acme ({_n(w)})").pk


def _link(w):
    sponsor_id = _sponsor(w)
    event = make_event(w.space, f"Arena {_n(w)}")
    row = EventSponsor.objects.create(event=event, makerspace=w.space, label=f"Acme ({_n(w)})")
    return SponsorEventLink.objects.create(makerspace=w.space, sponsor_id=sponsor_id, event_sponsor=row).pk


CELLS = {
    "admin-donation-campaign": Cell("patch", {"name": "Roof fund"}, 200, _campaign),
    "admin-donation-cancel": Cell("post", {"reason": "dup"}, 200, lambda w: _gift(w).pk),
    "admin-donation-claim-confirm": Cell("post", {}, 200, _claimed),
    "admin-donation-claim-reject": Cell("post", {"note": "Not received"}, 200, _claimed),
    "admin-donation-pledge": Cell("post", {"action": "pause"}, 200, _pledge),
    "admin-donation-receipt-reissue": Cell("post", {}, 200, _received),
    "admin-donation-return": Cell("post", {"reason": "asked"}, 200, _received),
    "admin-sponsor": Cell("patch", {"blurb": "Motors"}, 200, _sponsor),
    "admin-sponsor-archive": Cell("post", {}, 200, _sponsor),
    "admin-sponsor-restore": Cell("post", {}, 200, _archived),
    "admin-sponsor-charge-return": Cell("post", {"reason": "asked"}, 200,
                                        lambda w: _charge(w, settled=True)),
    "admin-sponsor-charges": Cell("post", {"amount": "1000", "description": "2026"}, 201, _sponsor),
    "admin-sponsor-event-link": Cell("delete", None, 204, _link),
    "admin-sponsor-event-links": Cell("post", lambda w: {"event_sponsor": _event_sponsor(w)}, 201, _sponsor),
    "admin-sponsor-logo-post": Cell("post", {"filename": "logo.png", "content_type": "image/png"},
                                    201, _sponsor),
    "admin-sponsor-logo-put": Cell("put", {"object_key": "sponsor/0/outside.png"}, 400, _sponsor),
    "admin-sponsor-logo-delete": Cell("delete", None, 200, _sponsor),
    "admin-sponsor-perk-fulfil": Cell("post", {"note": "Printed"}, 200, _perk),
    "admin-sponsor-tier": Cell("patch", {"name": "Platinum"}, 200, _tier),
}


def same(left, right):
    """Byte-identical answers: status and exact body."""
    assert (left.status_code, left.content) == (right.status_code, right.content)


# The three logo verbs share one URL name; every other cell is named after its route.
ROUTE = {**{name: name for name in CELLS}, "admin-sponsor-logo-post": "admin-sponsor-logo",
         "admin-sponsor-logo-put": "admin-sponsor-logo", "admin-sponsor-logo-delete": "admin-sponsor-logo"}
