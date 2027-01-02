import hmac
from urllib.parse import urlsplit

import requests
from django.conf import settings

from apps.accounts.attestation import AttestationRejected, AttestationUnavailable


def verify_apple_attestation(challenge, raw_challenge, payload):
    return verify_with_provider(
        settings.DEVICE_APPLE_ATTESTATION_VERIFY_URL,
        settings.DEVICE_APPLE_ATTESTATION_VERIFY_TOKEN,
        challenge, raw_challenge, payload,
    )


def verify_with_provider(url, token, challenge, raw_challenge, payload):
    try:
        parsed_url = urlsplit(str(url or ""))
        if parsed_url.scheme != "https" or not parsed_url.hostname or not token:
            raise AttestationUnavailable("Device attestation is unavailable.")
        response = requests.post(
            url,
            json={
                "challenge": raw_challenge, "platform": challenge.platform,
                "app_id": challenge.app_id,
                "signing_identity": challenge.signing_identity,
                "environment": challenge.environment, "attestation": payload,
            },
            headers={"Authorization": f"Bearer {token}"},
            timeout=settings.DEVICE_ATTESTATION_PROVIDER_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        data = response.json() if response.status_code == 200 else {}
    except (requests.RequestException, ValueError) as exc:
        raise AttestationUnavailable("Device attestation is unavailable.") from exc
    if not isinstance(data, dict):
        raise AttestationUnavailable("Device attestation is unavailable.")
    expected = (
        challenge.platform,
        challenge.app_id,
        challenge.signing_identity,
        challenge.environment,
        raw_challenge,
    )
    actual = (
        data.get('platform'),
        data.get('app_id'),
        data.get('signing_identity'),
        data.get('environment'),
        data.get('challenge'),
    )
    claims_match = all(
        isinstance(actual_value, str) and hmac.compare_digest(
            actual_value.encode("utf-8", "surrogatepass"), expected_value.encode("utf-8", "surrogatepass"),
        )
        for actual_value, expected_value in zip(actual, expected)
    )
    if data.get("verified") is not True or not claims_match:
        raise AttestationRejected("Attestation was rejected.")
    return data.get("subject")
