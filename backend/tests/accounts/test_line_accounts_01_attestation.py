"""The external attestation adapter validates the verifier's response shape."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.accounts import attestation, attestation_apple as adapter
from apps.accounts.attestation import AttestationRejected, AttestationUnavailable


@pytest.mark.parametrize("body,error", [
    ([], AttestationUnavailable),
    ({"verified": "false"}, AttestationRejected),
    ({"verified": True, "signing_identity": "é"}, AttestationRejected),
])
def test_invalid_external_attestation_returns_a_typed_refusal(body, error, monkeypatch):
    proof = {"platform": "apple", "app_id": "example.app", "signing_identity": "TEAMID1234",
             "environment": "production", "challenge": "test-proof", "subject": "test-key"}
    response = Mock(status_code=200, json=Mock(return_value={**proof, **body} if isinstance(body, dict) else body))
    post = Mock(return_value=response)
    monkeypatch.setattr(adapter.requests, "post", post)

    with pytest.raises(error):
        adapter.verify_with_provider("https://verify.example.test/", "test-token",
                                     SimpleNamespace(**proof), "test-proof", {})

    assert post.call_args.kwargs["allow_redirects"] is False


def test_attestation_checks_expiry_after_reading_locked_challenge(monkeypatch):
    deadline = datetime(2026, 12, 18, tzinfo=UTC)
    request = {"platform": "apple", "app_id": "example.app", "environment": "production"}
    row = SimpleNamespace(**request, registration=SimpleNamespace(**request), consumed_at=None,
                          expires_at=deadline, challenge_digest=attestation.challenge_digest("proof"), save=Mock())
    clock = deadline - timedelta(seconds=1)

    def first():
        nonlocal clock
        clock = deadline
        return row

    locked = Mock()
    locked.select_related.return_value.filter.return_value.first.side_effect = first
    monkeypatch.setattr(attestation.DeviceAttestationChallenge.objects, "select_for_update", lambda: locked)
    monkeypatch.setattr(attestation.transaction, "atomic", nullcontext)
    monkeypatch.setattr(attestation.timezone, "now", lambda: clock)
    monkeypatch.setattr(attestation, "registration_is_eligible", lambda registration: True)

    assert attestation.consume_attestation_challenge("proof", **request) is None
    assert row.consumed_at == deadline
    row.save.assert_called_once_with(update_fields=["consumed_at"])
