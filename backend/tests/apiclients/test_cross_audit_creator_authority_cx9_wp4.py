"""L01/decision 567: signed HTTP requests share one atomic rolling minute budget."""
from queue import Queue
from threading import Barrier, Thread

import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.db import connection, connections
from django.urls import reverse

from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.managed_hosting.throttle_rates import CACHE_KEY
from tests.apiclients.test_staff_reads_lane_f import read
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth]


def test_two_signed_requests_competing_for_last_minute_slot_have_one_exact_refusal(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    settings.API_CLIENT_AUTH_REQUIRED = True
    settings.APICLIENT_REQUIRE_NONCE = False
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    settings.INFRA_HOSTS = {"testserver"}
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache",
                                   "LOCATION": "wp4-atomic-client-minute"}}
    cache.clear()
    cache.set(CACHE_KEY, {"client_standard": "120/min"})
    monkeypatch.setattr("apps.apiclients.throttling.ClientTierRateThrottle.timer", lambda *_: 120.0)
    space = make_space("wp4-atomic-client")
    space.resource_limit_overrides = {"api_requests_per_minute": 1}
    space.public_site_enabled = True
    space.save(update_fields=["resource_limit_overrides", "public_site_enabled"])
    client, secret = ApiClient.issue(label="Last-slot client", makerspace=space, client_type="server",
        allowed_origins=["https://integration.example"], scopes=["public:read"])
    path = reverse("public-inventory", kwargs={"makerspace_slug": space.slug})
    before = AuditLog.objects.count()
    history_key = "throttle_client_standard_" + client.client_id + ":rolling"
    barrier, outcomes = Barrier(2, timeout=5), Queue()

    def worker():
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '3s'")
                cursor.execute("SET statement_timeout = '5s'")
            # Synchronize callers before admission. Waiting inside cache.get
            # would deadlock the atomic LocMem critical section (decision 567).
            barrier.wait(timeout=5)
            response = read(client, secret, path, HTTP_HOST="testserver")
            outcomes.put((response.status_code, response.json(), response.get("Retry-After")))
        except BaseException as error:
            outcomes.put(error)
        finally:
            connections.close_all()

    threads = [Thread(target=worker, daemon=True) for _ in range(2)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=15)
        assert [thread.is_alive() for thread in threads] == [False, False]
        results = [outcomes.get_nowait() for _ in range(2)]
        assert [value for value in results if isinstance(value, BaseException)] == []
        assert sorted(status for status, _, _ in results) == [200, 429]
        assert [(body["code"], wait) for status, body, wait in results if status == 429] == [("throttled", "60")]
        assert cache.get(history_key) == [120.0]
        assert AuditLog.objects.count() == before
    finally:
        barrier.abort()
        for thread in threads:
            thread.join(timeout=10)
        cache.clear()
