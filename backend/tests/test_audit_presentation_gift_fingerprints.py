"""A keyed gift's idempotency fingerprints are stored but never shown to staff (line-web-02-r3 F12)."""

from apps.audit import presentation


def test_a_keyed_gift_row_projects_without_its_fingerprints():
    meta, redacted = presentation.project_meta("donation.created", {
        "donation_id": 7, "amount": "10.00", "currency": "INR", "guest": False,
        "idempotency_key_fingerprint": "k" * 64, "idempotency_payload_fingerprint": "p" * 64,
    })
    assert meta == {"donation_id": 7, "amount": "10.00", "currency": "INR", "guest": False}
    assert "idempotency_key_fingerprint" not in meta and "idempotency_payload_fingerprint" not in meta
    assert redacted is True
