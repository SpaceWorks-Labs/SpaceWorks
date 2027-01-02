"""Account verification, token and merge registry constants."""

from datetime import timedelta

from django.utils.translation import gettext_lazy, gettext_noop

MERGE_MUTABLE_ATTRIBUTION_REASON = "Mutable ownership or attribution; moves to the survivor."
MERGE_STAFF_DECISION_HISTORY_REASON = "Append-only attribution of a staff decision; stays with the account that acted."
MERGE_DECISION_HISTORY_REASON = "Append-only attribution of a staff or member decision; stays with the account that acted."

PASSWORD_RESET_MAX_ATTEMPTS = 5
PASSWORD_RESET_BATCH_SIZE = 50
# Verification and retention agree on when an email or phone challenge is spent.
VERIFICATION_CHALLENGE_MAX_ATTEMPTS = 5
INVALID_VERIFICATION_CODE_TEXT = gettext_noop("Invalid or expired verification code.")
INVALID_VERIFICATION_CODE = gettext_lazy(INVALID_VERIFICATION_CODE_TEXT)

VERIFICATION_ONLY_SURFACE = "verification_only"
DEVICE_REFRESH_CLAIMS = ("device_grant_id", "device_family_id")
CLIENT_CHANNELS = ("web", "ios", "android", "api_client")

SPACE_MANAGER_ROLE = "space_manager"

# Sign-up and loan contact confirmation issue rows of the same challenge model.
EMAIL_VERIFICATION_TTL = timedelta(minutes=10)
EMAIL_VERIFICATION_RESEND_COOLDOWN = timedelta(seconds=60)
STAFF_API_PATH_PREFIXES = ("/api/v1/admin/", "/api/v1/procurement/", "/api/v1/guest-admin/")
