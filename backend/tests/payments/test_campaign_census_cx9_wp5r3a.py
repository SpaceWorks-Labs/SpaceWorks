"""Every resolver-mounted campaign quota writer, including archived restoration."""
import inspect
from functools import lru_cache
from pathlib import Path

import pytest
from django.urls import get_resolver, reverse

from apps.audit.models import AuditLog
from apps.payments.donations.models import DonationCampaign
from apps.payments.models import Payment
from tests.modules.switch_matrix_helpers import _methods, _walk
from tests.payments.ledger_fixtures_cx11b_g5 import seed
from tests.payments.route_support_cx11b_g5 import no_domain_writes
from tests.payments.test_quota_inventory_cx9_wp5r3a import APPS, quota_consumers

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
KEY = "donation_campaigns"


@lru_cache(maxsize=1)
def campaign_operations():
    consumers, operations = quota_consumers()[KEY], set()
    for _template, entry in _walk(get_resolver().url_patterns):
        cls = getattr(entry.callback, "cls", None)
        if cls is None:
            continue
        for method in _methods(entry.callback):
            action = getattr(entry.callback, "actions", {}).get(method.lower(), method.lower())
            handler = getattr(cls, action)
            source = inspect.getsourcefile(handler)
            if not source:
                continue
            try:
                relative = Path(source).resolve().relative_to(APPS).as_posix()
            except ValueError:
                continue
            owner = (relative, handler.__qualname__)
            if owner in consumers:
                operations.add((entry.name, method, owner))
    return tuple(sorted(operations))


def test_all_campaign_quota_writers_have_a_mounted_operation_and_supported_case():
    operations = campaign_operations()
    assert {owner for _name, _method, owner in operations} == quota_consumers()[KEY]
    assert {method for _name, method, _owner in operations} == {"POST", "PATCH"}
    assert len(operations) == 2, "A new mounting needs browser/native, quota and restoration cases"


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (DonationCampaign, Payment, AuditLog))


@pytest.mark.parametrize("operation", campaign_operations(), ids=lambda operation: operation[0])
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("scenario", ["zero", "last", "full", "unlimited"])
def test_each_campaign_creator_exact_quota_boundary_retained_rows_and_audit(operation, native, scenario):
    s = seed(native)
    name, method, _owner = operation
    limit = {"zero": 0, "last": 1, "full": 1, "unlimited": None}[scenario]
    s.space.resource_limit_overrides = {KEY: limit}
    s.space.save(update_fields=["resource_limit_overrides"])
    kwargs = {"makerspace_id": s.space.pk}
    if scenario == "full":
        DonationCampaign.objects.create(makerspace=s.space, name="Existing", slug="existing",
            currency="inr", created_by=s.actor)
    body = {"name": "تبرعات 🔧", "slug": "cx9-campaign"}
    if method == "PATCH":
        archived = DonationCampaign.objects.create(makerspace=s.space, name=body["name"], slug=body["slug"],
            currency="inr", created_by=s.actor, is_active=False)
        kwargs["pk"] = archived.pk
        body = {"is_active": True}
    url, before = reverse(name, kwargs=kwargs), snapshot()
    if scenario in {"zero", "full"}:
        with no_domain_writes():
            response = getattr(s.client, method.lower())(url, body, format="json")
        assert (response.status_code, response.json()["code"], response.json()["limit"]) == (
            409, KEY + "_quota_reached", str(limit),
        )
        assert snapshot() == before
        return
    response = getattr(s.client, method.lower())(url, body, format="json")
    assert response.status_code == (201 if method == "POST" else 200)
    row = DonationCampaign.objects.get(makerspace=s.space, slug="cx9-campaign")
    assert (row.name, row.is_active, row.currency) == ("تبرعات 🔧", True, "inr")
    assert response.json()["id"] == row.pk
    assert DonationCampaign.objects.filter(makerspace=s.space, is_active=True).count() == 1
    expected = "donation.campaign_created" if method == "POST" else "donation.campaign_updated"
    assert list(AuditLog.objects.filter(makerspace=s.space).order_by("pk").values_list("action", flat=True)) == [expected]
    assert list(Payment.objects.order_by("pk").values()) == before[1]


@pytest.mark.parametrize("operation", campaign_operations(), ids=lambda operation: operation[0])
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_campaign_quota_writer_cycle_keeps_data_and_money_independence(operation, native):
    from tests.payments.route_support_cx11b_g5 import cycle, hidden, world
    s = seed(native)
    s.space.enabled_modules = [key for key in s.space.enabled_modules if key != "payments"]
    s.space.enabled_features = [key for key in s.space.enabled_features if not key.startswith("charges.")]
    s.space.save(update_fields=["enabled_modules", "enabled_features"])
    name, method, _owner = operation
    kwargs, body = {"makerspace_id": s.space.pk}, {"name": "Campaign", "slug": "cx9-cycle"}
    if method == "PATCH":
        archived = DonationCampaign.objects.create(makerspace=s.space, name="Campaign", slug="cx9-cycle",
            currency="inr", created_by=s.actor, is_active=False)
        kwargs["pk"], body = archived.pk, {"is_active": True}

    def check(response):
        row = DonationCampaign.objects.get(pk=response.data["id"])
        assert (row.slug, row.is_active) == ("cx9-cycle", True)
        assert Payment.objects.filter(makerspace=s.space).count() == 1  # retained seed debt only

    expected = "donation.campaign_created" if method == "POST" else "donation.campaign_updated"
    cycle(world(s.space, s.client, reverse(name, kwargs=kwargs), method, body,
        on=(201 if method == "POST" else 200, None), audit=(expected,), check=check,
        probes=[hidden(s.foreign)]), "finance.donations", (404, "feature_disabled"))


def campaign_text_bounds():
    from apps.payments.donations.serializers_staff import CampaignSerializer
    return tuple((name, field.max_length) for name, field in CampaignSerializer().fields.items()
                 if not field.read_only and getattr(field, "max_length", None) is not None)


@pytest.mark.parametrize("operation", campaign_operations(), ids=lambda operation: operation[0])
@pytest.mark.parametrize("field,maximum", campaign_text_bounds())
def test_every_bounded_campaign_text_input_at_maximum_and_one_over(operation, field, maximum):
    from tests.modules.test_switch_matrix_objects_rest_isolation import rolled_back
    units = {"name": "ن", "slug": "x", "description": "d"}  # description bounded at 5000 (D01 rounds)
    assert {name for name, _maximum in campaign_text_bounds()} == set(units)
    assert dict(campaign_text_bounds()) == {"name": 120, "slug": 80, "description": 5000}
    s = seed(False)
    name, method, _owner = operation
    kwargs = {"makerspace_id": s.space.pk}
    body = {"name": "Campaign", "slug": "cx9-input"}
    if method == "PATCH":
        archived = DonationCampaign.objects.create(makerspace=s.space, name="Old", slug="cx9-input",
            currency="inr", created_by=s.actor, is_active=False)
        kwargs["pk"], body["is_active"] = archived.pk, True
    url, before = reverse(name, kwargs=kwargs), snapshot()
    with no_domain_writes():
        refused = getattr(s.client, method.lower())(url, {**body, field: units[field] * (maximum + 1)}, format="json")
    assert refused.status_code == 400
    assert refused.data[field][0].code == "max_length"
    assert snapshot() == before
    with rolled_back():
        accepted = getattr(s.client, method.lower())(url, {**body, field: units[field] * maximum}, format="json")
        assert accepted.status_code == (201 if method == "POST" else 200)
        assert getattr(DonationCampaign.objects.get(pk=accepted.data["id"]), field) == units[field] * maximum
    assert snapshot() == before
