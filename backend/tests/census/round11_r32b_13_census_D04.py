"""Round 32 lane B shard 13 (decisions 627, 760, 1016): API-client secret rotation grace window (ELAPSED 24 hours).

World: ``tests/test_apiclient_secret_rotation.py`` (an issued server client, its manager, signed public GETs).

* ``admin_api.api_client_views.ApiClientRotateSecretView.post``  rotating opens a grace window of exactly 24 elapsed hours: ``previous_secret_valid_until = now + 24 h`` and the audit entry records it.
* ``inventory.middleware_hmac.FrontendHMACMiddleware._is_valid``  the previous secret signs a request while ``previous_secret_valid_until > now`` (200 one microsecond before the window closes, 401 at the
  closing instant) and the new secret keeps working. The request timestamp uses the real wall clock (``time.time``), the grace window the frozen ``timezone.now``.
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as dj
from django.core.cache import cache

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

GRACE = timedelta(hours=24)


def rotated(case, patch):
    from apps.apiclients.models import ApiClient
    from tests.return_helpers import authenticated_client, make_member, make_space
    from tests.test_apiclient_secret_rotation import ORIGIN, _rotate
    for name, value in (("API_CLIENT_AUTH_REQUIRED", True), ("APICLIENT_REQUIRE_NONCE", True), ("HMAC_MAX_CLOCK_SKEW_SECONDS", 300),
                        ("HMAC_PROTECTED_PATH_PREFIXES", ["/api/public/", "/api/v1/public/"])):
        patch.setattr(dj, name, value, raising=False)
    cache.clear()
    tag = uuid4().hex[:8]
    space = make_space("r32b-rot-" + tag)
    manager = make_member("r32b-rot-mgr-" + tag, space)
    client, secret = ApiClient.issue(label="Rotating " + tag, makerspace=space, allowed_origins=[ORIGIN], created_by=manager,
                                     client_type="server", scopes=["public:read"])
    freeze(patch, case.now)
    response = _rotate(client, authenticated_client(manager))
    assert response.status_code == 200, (case.name, response.status_code, getattr(response, "data", None))
    return client, secret, response.data["client_secret"], case.now + GRACE


def rotate_post(case, patch):
    from apps.apiclients.models import ApiClient
    from apps.audit.models import AuditLog
    client, _old, _new, closes = rotated(case, patch)
    assert ApiClient.objects.get(pk=client.pk).previous_secret_valid_until == closes, case.name
    audit = AuditLog.objects.filter(action="api_client.secret_rotated", target_id=str(client.pk)).get()
    assert audit.meta["previous_secret_valid_until"] == closes.isoformat(), case.name


def is_valid(case, patch):
    from tests.test_apiclient_secret_rotation import _get
    client, old, new, closes = rotated(case, patch)
    freeze(patch, closes - EDGE)
    assert _get(client, old, "r32b-old-live-" + uuid4().hex[:8]).status_code == 200, case.name
    freeze(patch, closes)
    assert _get(client, old, "r32b-old-closed-" + uuid4().hex[:8]).status_code == 401, case.name
    assert _get(client, new, "r32b-new-" + uuid4().hex[:8]).status_code == 200, case.name


CASES = {
    key("admin_api.api_client_views", "ApiClientRotateSecretView.post"): rotate_post,
    key("inventory.middleware_hmac", "FrontendHMACMiddleware._is_valid"): is_valid,
}
DATABASE_CASES = set(CASES)
