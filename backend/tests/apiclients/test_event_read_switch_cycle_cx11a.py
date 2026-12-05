"""The API-read capability belongs to HMAC integrations; browser/native credentials never substitute."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from tests.apiclients.test_staff_reads_lane_f import issue, read
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("native", [False, True])
def test_event_api_read_switch_gates_signed_read_and_rejects_person_credentials(settings, native):
    settings.API_CLIENT_AUTH_REQUIRED = False
    settings.APICLIENT_REQUIRE_NONCE = False
    from cryptography.fernet import Fernet
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space, person, _, rows = world(native)
    integration, secret = issue(space, ["events:read"])
    path = reverse("integration-event-detail", kwargs={"pk": rows["event"].pk})
    before = domain_snapshot()
    for enabled in (True, False, True):
        if not enabled:
            field, original = disable(space, "events.api_read")
        elif 'original' in locals():
            restore(space, field, original)
        cache.clear()
        with no_domain_writes():
            response = read(integration, secret, path)
        assert response_pair(response) == ((200, None) if enabled else (404, "not_found")), getattr(response, "data", None)
        if enabled:
            assert response.data["id"] == rows["event"].pk
        unsigned = person.get(path)
        # The mandatory signature middleware owns this refusal, before DRF; it has no code field.
        assert (unsigned.status_code, unsigned.json()) == (401, {"detail": "Invalid client signature."})
        assert domain_snapshot() == before
