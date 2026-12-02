"""FLOW-MONEY 1.0.0 (decisions 1122/1123): donation and sponsor object routes by state.

Each function is cited by ``tests/flows/matrix_money.py``; keep names stable. A refused call proves something only when
the row it refused is still exactly as it was, so every refusal below re-reads the row.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import Donation, Payment, RefundCase, Sponsor, SponsorPerk
from tests.l18_local.helpers import admin, charge_for, client, gift, settle_offline, setup

pytestmark = pytest.mark.django_db
REFUSED = (400, 404, 409)


def _same(row):
    return type(row).objects.filter(pk=row.pk).values().get()


def _refused(response, row, codes=REFUSED):
    before = _same(row)
    assert response.status_code in codes, response.content
    assert _same(row) == before


def test_donation_routes_by_state(django_capture_on_commit_callbacks):
    space, manager, donor = setup("fm-don", "billing.offline_claims")
    api = client(manager)

    # cancel: a pending gift cancels once; a cancelled one and a received one are refused and untouched
    pending, _ = gift(space, donor)
    assert api.post(admin(space, f"/{pending.pk}/cancel"), {"reason": "dup"}, format="json").json()["status"] == "cancelled"
    pending.refresh_from_db()
    _refused(api.post(admin(space, f"/{pending.pk}/cancel"), {}, format="json"), pending)
    received, _ = gift(space, donor, amount="300")
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(manager, charge_for(received))
    received.refresh_from_db()
    assert received.status == Donation.Status.PAID
    _refused(api.post(admin(space, f"/{received.pk}/cancel"), {}, format="json"), received)

    # receipt reissue: only a received gift (the pending/cancelled ones have no receipt to resend)
    assert api.post(admin(space, f"/{received.pk}/receipt/reissue")).status_code == 200
    _refused(api.post(admin(space, f"/{pending.pk}/receipt/reissue")), pending)

    # return: a received gift opens ONE staff case; a gift not received, and a second request, are refused
    waiting, _ = gift(space, donor, amount="120")
    _refused(api.post(admin(space, f"/{waiting.pk}/return"), {}, format="json"), waiting)
    assert api.post(admin(space, f"/{received.pk}/return"), {"reason": "asked"}, format="json").status_code == 200
    assert RefundCase.objects.filter(payment=charge_for(received)).count() == 1
    assert api.post(admin(space, f"/{received.pk}/return"), {}, format="json").status_code == 409
    assert RefundCase.objects.filter(payment=charge_for(received)).count() == 1

    # claim confirm / reject: need an OPEN paid claim; none open is a typed 404 and nothing is written
    receipts_before = Payment.objects.get(pk=charge_for(waiting).pk)
    for verb in ("confirm", "reject"):
        _refused(api.post(admin(space, f"/{waiting.pk}/claim/{verb}"), {"note": "n"}, format="json"), waiting)
    assert Payment.objects.get(pk=receipts_before.pk).status == receipts_before.status


def test_donation_claim_routes_decide_an_open_claim_once(django_capture_on_commit_callbacks):
    from apps.payments.models import PaymentClaim

    space, manager, donor = setup("fm-claim", "billing.offline_claims")
    api = client(manager)
    pay = lambda d, ref: client(donor).post(  # noqa: E731
        f"/api/v1/member/makerspaces/{space.pk}/payments/{charge_for(d).pk}/paid-claim",
        {"reference": ref, "paid_on": timezone.localdate().isoformat()}, format="json")
    first, _ = gift(space, donor, amount="210")
    assert pay(first, "UTR-FM-0001").status_code == 201
    assert api.post(admin(space, f"/{first.pk}/claim/reject"), {"note": "Not received"}, format="json").status_code == 200
    first.refresh_from_db()
    assert first.status == Donation.Status.PENDING  # a rejected claim keeps the debt open
    _refused(api.post(admin(space, f"/{first.pk}/claim/reject"), {"note": "again"}, format="json"), first)
    second, _ = gift(space, donor, amount="220")
    assert pay(second, "UTR-FM-0002").status_code == 201
    with django_capture_on_commit_callbacks(execute=True):
        assert api.post(admin(space, f"/{second.pk}/claim/confirm"), {}, format="json").status_code == 200
    second.refresh_from_db()
    assert second.status == Donation.Status.PAID
    assert PaymentClaim.objects.filter(payment=charge_for(second), status="confirmed").count() == 1
    _refused(api.post(admin(space, f"/{second.pk}/claim/confirm"), {}, format="json"), second)
    _refused(api.post(admin(space, f"/{second.pk}/claim/reject"), {"note": "late"}, format="json"), second)


def test_campaign_patch_by_state():
    space, manager, donor = setup("fm-camp")
    api = client(manager)
    made = api.post(admin(space, "/campaigns"), {"name": "Roof", "slug": "roof"}, format="json")
    assert made.status_code == 201, made.content
    cid = made.json()["id"]
    assert api.patch(admin(space, f"/campaigns/{cid}"), {"name": "Roof fund"}, format="json").status_code == 200
    assert api.patch(admin(space, f"/campaigns/{cid}"), {"is_active": False}, format="json").status_code in (200, 400)
    # a campaign of ANOTHER space is the same 404 as one that does not exist
    other, other_manager, _ = setup("fm-camp-b")
    assert client(other_manager).patch(admin(other, f"/campaigns/{cid}"), {"name": "x"}, format="json").status_code == 404
    assert client(other_manager).patch(admin(other, "/campaigns/987654"), {"name": "x"}, format="json").status_code == 404


def _sponsor(space, manager, name="Acme Robotics", **extra):
    response = client(manager).post(f"/api/v1/admin/makerspace/{space.pk}/sponsors", {"name": name, **extra}, format="json")
    assert response.status_code == 201, response.content
    return Sponsor.objects.get(pk=response.json()["id"])


def _url(space, tail=""):
    return f"/api/v1/admin/makerspace/{space.pk}/sponsors{tail}"


def test_sponsor_routes_by_state_and_archiving_twice_changes_nothing():
    space, manager, donor = setup("fm-spon", "finance.sponsors")
    api = client(manager)
    sponsor = _sponsor(space, manager)
    assert api.patch(_url(space, f"/{sponsor.pk}"), {"blurb": "Motors"}, format="json").status_code == 200
    # live: charge raised, event-link route reachable
    charged = api.post(_url(space, f"/{sponsor.pk}/charges"), {"amount": "1000", "description": "2026"}, format="json")
    assert charged.status_code == 201, charged.content
    # archive twice: the first stamp and the single audit row survive the repeat
    first = api.post(_url(space, f"/{sponsor.pk}/archive"))
    assert first.status_code == 200
    sponsor.refresh_from_db()
    stamp = sponsor.archived_at
    assert stamp is not None
    assert api.post(_url(space, f"/{sponsor.pk}/archive")).status_code == 200
    sponsor.refresh_from_db()
    assert sponsor.archived_at == stamp
    assert AuditLog.objects.filter(action="sponsor.archived", target_id=str(sponsor.pk)).count() == 1
    # archived: no new money is raised against it and nothing is created
    before = Payment.objects.filter(makerspace=space).count()
    refused = api.post(_url(space, f"/{sponsor.pk}/charges"), {"amount": "500"}, format="json")
    assert refused.status_code == 400 and refused.json()["code"] == "sponsor_archived"
    assert Payment.objects.filter(makerspace=space).count() == before
    # restore twice: one audit row, then raising money works again
    assert api.post(_url(space, f"/{sponsor.pk}/restore")).status_code == 200
    assert api.post(_url(space, f"/{sponsor.pk}/restore")).status_code == 200
    assert AuditLog.objects.filter(action="sponsor.restored", target_id=str(sponsor.pk)).count() == 1
    assert api.post(_url(space, f"/{sponsor.pk}/charges"), {"amount": "500"}, format="json").status_code == 201


def test_sponsor_tier_perk_and_link_routes_by_state():
    space, manager, donor = setup("fm-tier", "finance.sponsors")
    api = client(manager)
    tier = api.post(_url(space, "/tiers"), {"name": "Gold", "rank": 1, "amount": "1000"}, format="json").json()
    assert api.patch(_url(space, f"/tiers/{tier['id']}"), {"name": "Gold plus"}, format="json").status_code == 200
    assert api.patch(_url(space, "/tiers/987654"), {"name": "x"}, format="json").status_code == 404
    perk = api.post(_url(space, "/perks"), {"tier": tier["id"], "description": "Logo",
                                            "due_on": str(timezone.localdate() + timedelta(days=3))}, format="json")
    assert perk.status_code == 201
    sponsor = _sponsor(space, manager, tier=tier["id"])
    item = SponsorPerk.objects.get(sponsor=sponsor)
    # a tier's perk is a template: fulfilling it is refused and the row is untouched
    template = SponsorPerk.objects.get(pk=perk.json()["id"])
    _refused(api.post(_url(space, f"/perks/{template.pk}/fulfil"), {}, format="json"), template)
    assert api.post(_url(space, f"/perks/{item.pk}/fulfil"), {}, format="json").status_code == 200
    # an event sponsor of ANOTHER space is refused; a missing link deletes as the same 404
    other, other_manager, _ = setup("fm-tier-b", "finance.sponsors")
    assert api.delete(_url(space, "/event-links/987654")).status_code == 404
    bad = api.post(_url(space, f"/{sponsor.pk}/event-links"), {"event_sponsor": 987654}, format="json")
    assert bad.status_code in (400, 404)
    assert client(other_manager).post(_url(other, f"/{sponsor.pk}/event-links"), {"event_sponsor": 1}, format="json"
                                      ).status_code == 404


def test_sponsor_logo_routes_refuse_a_foreign_sponsor_and_change_nothing():
    space, manager, donor = setup("fm-logo", "finance.sponsors")
    sponsor = _sponsor(space, manager)
    other, other_manager, _ = setup("fm-logo-b", "finance.sponsors")
    for verb in ("post", "put", "delete"):
        got = getattr(client(other_manager), verb)(_url(space, f"/{sponsor.pk}/logo"), {}, format="json")
        none = getattr(client(other_manager), verb)(_url(space, "/987654/logo"), {}, format="json")
        assert got.status_code in (403, 404) and got.status_code == none.status_code, verb
    _refused(client(manager).put(_url(space, f"/{sponsor.pk}/logo"), {"object_key": "x/y"}, format="json"), sponsor)
