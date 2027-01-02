"""backend-B24-r2 F9 (decision 2234): a wiped request holds no space details and still has a readable label."""
from apps.hosting_requests.models import HostingRequest
from apps.hosting_requests.retention import REDACTED_VALUES


def test_the_wipe_covers_every_detail_that_names_the_space():
    assert {"space_name", "proposed_slug", "location"} <= {key for key, value in REDACTED_VALUES.items() if value == ""}


def test_a_wiped_request_is_labelled_by_its_number():
    assert str(HostingRequest(pk=12, status="rejected", space_name="")).startswith("Request 12, details removed (")
    assert str(HostingRequest(pk=12, status="accepted", space_name="Forge")).startswith("Forge (")
