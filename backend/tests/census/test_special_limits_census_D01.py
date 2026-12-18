"""D01 reservations, single-file cap, boolean entitlement and real HMAC rate cap."""
import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models_email import DailyOtpEmailCounter
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.integrations.models import DailyNotificationCounter
from apps.integrations.models_sms import DailyOtpSmsCounter
from apps.makerspaces import limits_reservations as reservations
from apps.makerspaces.limits_core import PLATFORM_LIMIT_KEYS
from apps.makerspaces.limits_uploads import check_upload_headroom, check_upload_size
from apps.makerspaces.limits_usage import custom_domain_allowed
from apps.managed_hosting.models_hosting_type import SpaceHostingType
from tests.apiclients.test_staff_reads_lane_f import read
from tests.census.quota_contracts_census_D01 import key_groups, parameters
from tests.census.test_quotas_census_D01 import quota_world, refused, snapshot, with_limit
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform, pytest.mark.area_api_contract]
GROUPS = key_groups()


@pytest.fixture(autouse=True)
def isolated_limits(settings):
    settings.MANAGED_PLANS_ENABLED = False
    settings.PLATFORM_DOMAIN_SUFFIX = ""


@pytest.mark.parametrize("key", parameters(GROUPS["notification_reservation"]))
def test_each_daily_channel_zero_then_last_reservation_then_one_more(quota_world, key):
    space = quota_world
    audits = tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True))
    assert DailyNotificationCounter.objects.filter(makerspace=space, channel=key).count() == 0
    assert reservations.reserve_notification_quota(with_limit(space, key, 0), key) is False
    row = DailyNotificationCounter.objects.get(makerspace=space, channel=key)
    assert (row.day, row.count) == (timezone.now().date(), 0)
    maximum = with_limit(space, key, 1)
    assert reservations.reserve_notification_quota(maximum, key) is True
    assert reservations.reserve_notification_quota(maximum, key) is False
    assert list(DailyNotificationCounter.objects.filter(makerspace=space, channel=key)
                .values_list("day", "count")) == [(row.day, 1)]
    # The only audit rows are the operational quota-warning receipts (operation_failure_policy.quota_warning):
    # the zero cap is 100% used (80% is skipped for a zero cap), the one-cap fires its 80% step; the 100% receipt
    # already exists for the day, so the refused reservation adds none.
    added = AuditLog.objects.exclude(pk__in=audits).order_by("pk")
    assert [(row.action, row.meta["quota_key"], row.meta["threshold"]) for row in added] == [
        ("operations.quota_warning", "daily." + key, 100), ("operations.quota_warning", "daily." + key, 80)]


@pytest.mark.parametrize("key", parameters(GROUPS["upload_cap"]))
def test_single_file_zero_one_and_one_more_never_charge_storage(quota_world, key):
    assert key == "upload_bytes", "New single-file cap requires its own upload seam"
    previous = snapshot(quota_world)
    for check in (check_upload_size, check_upload_headroom):
        response = refused(lambda: check(with_limit(quota_world, key, 0), 1), 400, "upload_limit")
        assert str(response.data["detail"]) == str(response.data["limit"])
        assert check(with_limit(quota_world, key, 1), 1) is None
        response = refused(lambda: check(with_limit(quota_world, key, 1), 2), 400, "upload_limit")
        assert str(response.data["detail"]) == str(response.data["limit"])
    assert snapshot(quota_world) == previous


@pytest.mark.parametrize("key", parameters(GROUPS["boolean"]))
def test_boolean_entitlement_has_exact_zero_and_one_states(quota_world, key, settings):
    assert key == "custom_domain", "New boolean quota requires its actual permission seam"
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    SpaceHostingType.objects.update_or_create(makerspace=quota_world, defaults={"hosting_type": "hosted"})
    previous = snapshot(quota_world)
    for value, expected in ((0, False), (False, False), (1, True), (True, True)):
        assert custom_domain_allowed(with_limit(quota_world, key, value)) is expected
    assert snapshot(quota_world) == previous


@pytest.mark.parametrize("key", sorted(PLATFORM_LIMIT_KEYS))
def test_each_global_otp_zero_last_reservation_and_one_more_are_exact(quota_world, key, settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    settings.OTP_SMS_DAILY_CAP = None
    contracts = {"otp_email": (DailyOtpEmailCounter, reservations.reserve_platform_otp_quota),
                 "otp_sms": (DailyOtpSmsCounter, reservations.reserve_platform_otp_sms_quota)}
    model, reserve = contracts[key]
    audits = tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True))
    settings.MANAGED_RESOURCE_LIMITS = {key: 0}
    assert reserve() is False
    counter = model.objects.get(day=timezone.now().date())
    assert counter.count == 0
    settings.MANAGED_RESOURCE_LIMITS = {key: 1}
    assert reserve() is True
    assert reserve() is False
    assert list(model.objects.filter(day=counter.day).values_list("count", flat=True)) == [1]
    assert tuple(AuditLog.objects.order_by("pk").values_list("pk", flat=True)) == audits


@pytest.mark.parametrize("key", parameters(GROUPS["api_rate"]))
@pytest.mark.parametrize("cap", [0, 1, 2])
def test_api_rate_zero_max_and_one_more_use_real_hmac_and_exact_http_error(key, cap, settings):
    assert key == "api_requests_per_minute", "New rate key needs its own real request contract"
    settings.API_CLIENT_AUTH_REQUIRED = True
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.INFRA_HOSTS = {"testserver"}
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                   "LOCATION": f"census-d01-rate-{cap}"}}
    cache.clear()
    space = make_space(f"census-d01-rate-{cap}")
    space.resource_limit_overrides = {key: cap}
    space.public_site_enabled = True
    space.save(update_fields=["resource_limit_overrides", "public_site_enabled"])
    client, secret = ApiClient.issue(label="D01 rate", makerspace=space, client_type="server",
                                    allowed_origins=["https://integration.example"], scopes=["public:read"])
    path = reverse("public-inventory", kwargs={"makerspace_slug": space.slug})
    previous = snapshot(space)
    client_count = ApiClient.objects.filter(makerspace=space).count()
    try:
        for _ in range(cap):
            response = read(client, secret, path, HTTP_HOST="testserver")
            assert response.status_code == 200
            assert response.json() == {"count": 0, "next": None, "previous": None, "results": []}
        response = read(client, secret, path, HTTP_HOST="testserver")
        assert response.status_code == 429
        assert response.json()["code"] == "throttled"
        assert ApiClient.objects.filter(makerspace=space).count() == client_count == 1
        assert snapshot(space) == previous
    finally:
        cache.clear()
