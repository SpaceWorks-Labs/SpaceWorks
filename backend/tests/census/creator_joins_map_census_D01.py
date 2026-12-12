"""Pinned creator-join map for test_creator_joins_census_D01 (CX9 C4, decision 587).

``creator_joins_census_D01.json`` holds, per admission site (``creator_sites_census_D01``):
``keys`` (static limit keys), ``roots`` (creator roots from the reverse call graph, with transport),
``joins`` keyed by exact (site, actual key, creator root, transport), each with independently observed
refusal, admission and last-slot proofs. ``gaps`` uses that same tuple identity. Legacy site-only
observations have no proof credit. The completion assertion requires the gap map to be empty.

Keys without a static site are enforced through a seam named here, with its proof.
"""
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("creator_joins_census_D01.json")
CHANNEL_SEAMS = (
    "integrations/delivery_tests.py::queue_destination_test", "integrations/dispatch_channels.py::dispatch_channel",
    "integrations/dispatch_destination.py::deliver_text_to_destination", "integrations/messaging/eligibility.py::reserve_quota",
    "integrations/notification_quotas.py::reserve",
)
SPECIAL = "tests/census/test_special_limits_census_D01.py"
SEAM_KEYS = {  # key -> (sites that enforce it dynamically, cited gate proofs)
    **{key: (CHANNEL_SEAMS, (f"{SPECIAL}::test_each_daily_channel_zero_then_last_reservation_then_one_more",))
       for key in ("telegram", "slack", "mattermost", "discord", "webhook", "sms", "whatsapp")},
    **{key: (CHANNEL_SEAMS, ("tests/census/test_quotas_census_D01.py::test_platform_credentials_zero_exact_capacity_and_one_more_return_exact_refusal",))
       for key in ("platform_sms_monthly", "platform_whatsapp_monthly", "platform_push_monthly")},
    # check_quota(..., "bookings"/"events") also checks the monthly quota inside the shared helper.
    "bookings_monthly": (("bookings/services_bookings.py::create_booking",),
                         ("tests/bookings/test_recurring_limits_cx7_p4b.py::test_recurring_monthly_max_next_exact_refusal_rolls_back_whole_batch",)),
    "api_requests_per_minute": (("apiclients/throttling.py::ClientTierRateThrottle._apply_space_limit",),
                                ("tests/apiclients/test_quota_http_boundary_cx7.py::test_last_request_passes_next_returns_typed_429_and_other_client_is_independent",)),
    "custom_domain": (("makerspaces/limits_usage.py::custom_domain_allowed",),
                      ("tests/makerspaces/test_custom_domain_boundary_cx7.py::test_hosted_domain_grant_allows_change_and_revocation_refuses_next_without_erasing_it",)),
}


@lru_cache(maxsize=1)
def load():
    return json.loads(DATA.read_text(encoding="utf-8"))


def citation_of(nodeid):
    """``tests/x.py::test_name[param]`` -> ``tests/x.py::test_name`` (class-qualified ids kept)."""
    return nodeid.split("[", 1)[0]
