"""Every reason the mail pipeline really stores is read back as the right answer (backend-B23 r5 F1). No database."""

from types import SimpleNamespace

import pytest

from apps.integrations.dispatch_outbox import DAILY_QUOTA_REASON, DISABLED_EMAIL_REASONS
from apps.integrations.mail_outcome import outcome


@pytest.mark.parametrize("error,reason", [
    *((error, "email_off") for error in sorted(DISABLED_EMAIL_REASONS)),
    ("platform_email_disabled", "email_off"), ("email_address_suppressed", "address_blocked"),
    ("email_member_opted_out", "opted_out"), (DAILY_QUOTA_REASON, "limit_reached"), ("anything else", "failed"),
])
def test_each_stored_reason(error, reason):
    log = SimpleNamespace(status="skipped", error=error, source_metadata={})
    assert outcome(log) == {"sent": False, "reason": reason}
