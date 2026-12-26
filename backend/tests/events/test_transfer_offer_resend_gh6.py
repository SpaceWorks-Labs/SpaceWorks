"""A ticket offer mail closed unsent is replaced by one with a new link (gh6)."""
import pytest

from apps.events import transfer_resend


def test_the_resend_reads_the_reason_the_mail_recovery_writes():
    stale = pytest.importorskip("apps.integrations.stale_pending")
    assert transfer_resend.NOT_SENT == stale.NOT_SENT_IN_TIME
