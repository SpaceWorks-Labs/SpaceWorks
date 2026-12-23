"""Tell registered Apple devices that a pass changed (APNs pass-update push).

An empty-payload push to each device's push token, topic = the Pass Type ID, using
the pass certificate for TLS client auth (the space's, else the platform's). A failed push
never blocks a card; the device also re-checks on its own schedule.

Each device succeeds or fails alone. A token is reported gone only on Apple's explicit
answers (410, or `BadDeviceToken`); anything else is a failure worth retrying.
"""
import logging
import os
import tempfile
from dataclasses import dataclass, field

from .credentials import apple_for

logger = logging.getLogger(__name__)
APNS = "https://api.push.apple.com/3/device/"


@dataclass
class PushResult:
    delivered: list = field(default_factory=list)  # registration ids
    gone: list = field(default_factory=list)
    failed: list = field(default_factory=list)


def _outcome(response, result, pk):
    if response.status_code == 200:
        result.delivered.append(pk)
        return
    reason = ""
    if response.status_code == 400:
        try:
            reason = response.json().get("reason", "")
        except (ValueError, AttributeError):
            reason = ""
    if response.status_code == 410 or reason == "BadDeviceToken":
        result.gone.append(pk)
    else:
        result.failed.append(pk)


def notify(wallet_pass):
    """Push to every registration of this pass that is still waiting -> PushResult."""
    import httpx
    rows = [row for row in wallet_pass.devices.filter(push_pending=True).order_by("pk") if row.push_token]
    result = PushResult()
    if not rows:
        return result
    creds = apple_for(wallet_pass.makerspace_id)
    if creds is None:
        result.failed = [row.pk for row in rows]
        return result
    paths = []
    try:
        # httpx takes certificate FILES; they live only for this push (mkstemp is 0600) and are removed after.
        for blob in (creds.cert_pem, creds.key_pem):
            handle, path = tempfile.mkstemp(suffix=".pem")
            paths.append(path)
            with os.fdopen(handle, "wb") as file:
                file.write(blob)
        with httpx.Client(http2=True, cert=tuple(paths), timeout=10) as client:
            for row in rows:
                try:
                    response = client.post(APNS + row.push_token, json={},
                                           headers={"apns-topic": creds.pass_type_id})
                    _outcome(response, result, row.pk)
                except Exception:  # one unusable token must never stop the devices after it
                    logger.warning("wallet_apple_push_failed", extra={"pass_id": wallet_pass.pk})
                    result.failed.append(row.pk)
    except Exception:
        logger.warning("wallet_apple_push_failed", extra={"pass_id": wallet_pass.pk})
    finally:
        for path in paths:
            try:
                os.remove(path)
            except OSError:
                pass
    answered = {*result.delivered, *result.gone, *result.failed}
    result.failed += [row.pk for row in rows if row.pk not in answered]
    return result
