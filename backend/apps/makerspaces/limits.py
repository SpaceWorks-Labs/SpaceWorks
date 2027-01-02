"""Managed-platform fair-use limits; deliberately dormant on self-hosts."""

from apps.makerspaces import domain_verification
from apps.makerspaces.limits_core import (
    BOOLEAN_LIMIT_KEYS,
    CAP_LIMIT_KEYS,
    KNOWN_LIMIT_KEYS,
    NUMERIC_LIMIT_KEYS,
    RESOURCE_LABELS,
    resource_limit,
)
from apps.makerspaces.limits_reservations import (
    reserve_notification_quota,
    reserve_platform_otp_quota,
    reserve_platform_otp_sms_quota,
)
from apps.makerspaces.limits_usage import (
    _api_clients,
    _assets,
    _bookings,
    _COUNTERS,
    _data_exports,
    _emails,
    _events,
    _machine_service_open,
    _machine_service_submit,
    _machines,
    _members,
    _print_requests,
    _products,
    _staff,
    _storage,
    add_storage,
    charge_storage_locked,
    check_quota,
    custom_domain_allowed,
    free_storage,
    release_storage_locked,
)
from apps.makerspaces.limits_uploads import check_upload_headroom, check_upload_size, charge_upload, upload_cap
from apps.makerspaces.limits_validation import validate_resource_limit_overrides


def is_self_host():
    """Compatibility seam shared by every split limit implementation."""
    from apps.managed_hosting.availability import hosting_enabled

    return domain_verification.is_self_host() and not hosting_enabled()
