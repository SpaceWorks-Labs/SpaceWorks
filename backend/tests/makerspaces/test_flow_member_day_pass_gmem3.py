"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the day-pass product routes and the member purchase.

Live = an open product; closed = an archived one (never deleted, never editable, never sold).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import DayPassProduct, GuestPass
from tests.makerspaces.l4_helpers import features_off, features_on, space_with_manager
from tests.makerspaces.test_membership_j1 import user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _space(slug):
    space, manager = space_with_manager(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"membership"})
    space.save(update_fields=["enabled_modules"])
    features_on(space, "guest_passes", "day_passes")
    return space, authenticated_client(manager)


def test_create_edit_and_archive_a_free_product_then_refuse_every_further_edit():
    space, staff = _space("gmem3-dp-life")
    created = staff.post(reverse("admin-day-pass-products", args=[space.pk]), {"name": "Open day", "amount": "0"}, format="json")
    assert created.status_code == 201
    pid = created.json()["id"]
    detail = reverse("admin-day-pass-product", args=[space.pk, pid])
    assert staff.patch(detail, {"name": "Open day 2"}, format="json").status_code == 200
    archive = reverse("admin-day-pass-product-archive", args=[space.pk, pid])
    assert staff.post(archive).status_code == 200
    stamp = DayPassProduct.objects.get(pk=pid).archived_at
    assert stamp is not None
    again = staff.post(archive)  # idempotent: the first stamp and one audit row stay
    assert again.status_code == 200
    assert DayPassProduct.objects.get(pk=pid).archived_at == stamp
    assert AuditLog.objects.filter(makerspace=space, action="membership.day_pass_product_archived").count() == 1
    refused = staff.patch(detail, {"name": "Renamed after archive"}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (400, "product_archived")
    assert DayPassProduct.objects.get(pk=pid).name == "Open day 2"


def test_a_priced_product_is_recorded_as_money_owed_and_a_negative_price_is_refused():
    """Money owed is recorded by default (charge tracking has no module clause), so a priced pass is accepted."""
    space, staff = _space("gmem3-dp-price")
    url = reverse("admin-day-pass-products", args=[space.pk])
    created = staff.post(url, {"name": "Paid day", "amount": "5.00", "currency": "usd"}, format="json")
    assert created.status_code == 201
    from decimal import Decimal
    assert Decimal(str(DayPassProduct.objects.get(pk=created.json()["id"]).amount)) == Decimal("5")
    negative = staff.post(url, {"name": "Negative", "amount": "-1.00", "currency": "usd"}, format="json")
    assert negative.status_code == 400 and "amount" in negative.json()
    assert DayPassProduct.objects.filter(makerspace=space).count() == 1


def test_a_missing_product_and_a_product_of_another_space_answer_the_same_404():
    space, staff = _space("gmem3-dp-foreign")
    other, _other_staff = _space("gmem3-dp-foreign-b")
    theirs = DayPassProduct.objects.create(makerspace=other, name="Theirs", amount=0)
    for name in ("admin-day-pass-product", "admin-day-pass-product-archive"):
        call = staff.patch if name == "admin-day-pass-product" else staff.post
        missing = call(reverse(name, args=[space.pk, 999999]), {}, format="json")
        foreign = call(reverse(name, args=[space.pk, theirs.pk]), {}, format="json")
        assert missing.status_code == foreign.status_code == 404 and missing.json() == foreign.json()
    theirs.refresh_from_db()
    assert theirs.archived_at is None and theirs.name == "Theirs"


def test_every_day_pass_product_route_is_404_while_the_switch_is_off():
    space, staff = _space("gmem3-dp-off")
    product = DayPassProduct.objects.create(makerspace=space, name="Day", amount=0)
    features_off(space, "day_passes")
    assert staff.post(reverse("admin-day-pass-products", args=[space.pk]), {"name": "X", "amount": "0"}, format="json").status_code == 404
    assert staff.patch(reverse("admin-day-pass-product", args=[space.pk, product.pk]), {"name": "X"}, format="json").status_code == 404
    assert staff.post(reverse("admin-day-pass-product-archive", args=[space.pk, product.pk])).status_code == 404
    product.refresh_from_db()
    assert (product.name, product.archived_at) == ("Day", None)


def test_the_member_cannot_buy_an_archived_product_and_no_pass_is_issued():
    space, staff = _space("gmem3-dp-buy")
    product = DayPassProduct.objects.create(makerspace=space, name="Free day", amount=0)
    buyer = authenticated_client(user("gmem3-dp-buyer"))
    url = reverse("member-day-pass-purchase", args=[space.pk, product.pk])
    assert buyer.post(url, {}, format="json").status_code == 201
    assert staff.post(reverse("admin-day-pass-product-archive", args=[space.pk, product.pk])).status_code == 200
    refused = buyer.post(url, {}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (404, "product_unavailable")
    assert GuestPass.objects.filter(makerspace=space, kind="day").count() == 1
