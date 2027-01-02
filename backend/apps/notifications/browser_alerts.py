"""Opt-in browser notifications for the personal inbox (X38, `notifications.web_push`).

A person opts in per space from their browser; each new inbox row they receive in that
space is then pushed to their subscribed browsers as an encrypted W3C Web Push message
(title, a short summary and the in-app link -- the same text the inbox already shows).
Riding the in-app channel means the person's existing channel choice, mutes and quiet
hours already decided that this row exists. Dormant until the deployment sets
`WEB_PUSH_VAPID_PRIVATE_KEY` and `WEB_PUSH_VAPID_SUBJECT`.

Subscription endpoints are user-supplied URLs the server will POST to, so only the
public push services are accepted (HTTPS, port 443, an allow-listed host): no SSRF.
A 404/410 from the push service retires the subscription; five failures in a row too.
"""

import json
import logging
import urllib.error
import urllib.request
from hashlib import sha256
from urllib.parse import urlsplit

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.security_not_me_left import is_dead
from apps.core.lock_order import lock_makerspaces

logger = logging.getLogger(__name__)
FEATURE = "notifications.web_push"
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com",
              "web.push.apple.com")
PUSH_SUFFIXES = (".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
MAX_FAILURES = 5
MAX_PUSHES = 10  # browsers one notice is sent to
SENT_SECONDS = 24 * 60 * 60


def configured():
    return bool((settings.WEB_PUSH_VAPID_PRIVATE_KEY or "").strip() and (settings.WEB_PUSH_VAPID_SUBJECT or "").strip())


def public_key():
    from .browser_alert_crypto import public_key as derive
    return derive(settings.WEB_PUSH_VAPID_PRIVATE_KEY.strip()) if configured() else ""


def allowed_endpoint(endpoint):
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and not parts.password
            and (host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES)) and len(endpoint) <= 1024)


def endpoint_hash(endpoint):
    return sha256(endpoint.encode()).hexdigest()


def enqueue(row_id):
    try:
        if configured():
            deliver_browser_alert.delay(row_id)
    except Exception:
        logger.warning("browser_alert_enqueue_failed", extra={"row_id": row_id})


def _payload(row):
    body = {"title": row.title[:120], "body": (row.summary or "")[:240], "url": row.link or "/",
            "tag": str(row.event_key)}
    return json.dumps(body, separators=(",", ":")).encode()


def _post(subscription, payload):
    from .browser_alert_crypto import encrypt, vapid_headers
    endpoint = subscription.get_endpoint()
    if not allowed_endpoint(endpoint):
        return 410
    body = encrypt(payload, subscription.p256dh, subscription.get_auth_secret())
    headers = vapid_headers(endpoint, settings.WEB_PUSH_VAPID_PRIVATE_KEY.strip(),
                            settings.WEB_PUSH_VAPID_SUBJECT.strip())
    request = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


@shared_task
def deliver_browser_alert(row_id):
    from apps.makerspaces.platform import feature_enabled, module_enabled
    from .models_inbox import NotificationInboxRow
    row = NotificationInboxRow.objects.select_related("makerspace").filter(pk=row_id).first()
    if (row is None or not configured() or not module_enabled(row.makerspace, "notifications")
            or not feature_enabled(row.makerspace, FEATURE)):
        return 0
    try:
        return _deliver(row)
    except Exception:
        # A frozen or migrating tenant: no browser alert; nothing else depends on it.
        logger.info("browser_alert_skipped", extra={"row_id": row_id})
        return 0


def _deliver(row):
    """Read briefly, push without holding the space, then save each result under its lock.

    A push service can take seconds per browser, so nothing that needs the space row waits for it.
    """
    from apps.tenant_migration.gate_runtime import tenant_write

    from .models_browser_alerts import BrowserAlertSubscription
    with tenant_write(row.makerspace_id):  # a closed space is refused before the first push
        live = BrowserAlertSubscription.objects.filter(
            makerspace=row.makerspace, user_id=row.user_id, revoked_at__isnull=True)
        ids = list(live.order_by("pk").values_list("pk", flat=True))
    sent, pushed, unsaved = 0, 0, []
    payload = _payload(row)
    for pk in ids:
        if pushed == MAX_PUSHES:
            break
        # Read again right before each push: the person may have switched this browser off during the ones before.
        subscription = live.filter(pk=pk).first()
        if subscription is None or is_dead(subscription):
            continue
        # A task that runs again (a worker died, a result was refused) must not push the same notice twice.
        if not cache.add(f"browser-alert:{row.pk}:{subscription.pk}", 1, SENT_SECONDS):
            continue
        pushed += 1
        try:
            status = _post(subscription, payload)
        except Exception:
            status = 0
        delivered = status in (200, 201, 202)
        if not delivered and status not in (404, 410):
            # Transport outage or push-service refusal: one sanitized diagnostic, no provider detail or endpoint.
            logger.warning("browser_alert_unavailable", extra={
                "row_id": row.pk, "subscription_id": subscription.pk, "status": status,
                "error_code": "browser_alert_unavailable"})
        sent += delivered
        try:
            _record(row, subscription, status, delivered)
        except Exception:  # the space closed during the push: the other browsers still get this notice
            unsaved.append({"subscription_id": subscription.pk, "status": status})
    if unsaved:
        logger.warning("browser_alert_not_recorded", extra={"row_id": row.pk, "unsaved": unsaved})
    return sent


def _record(row, subscription, status, delivered):
    from apps.tenant_migration.gate_runtime import tenant_write

    from .models_browser_alerts import BrowserAlertSubscription
    now = timezone.now()
    # The counter is applied to the row re-read under its lock: two overlapping deliveries to one subscription
    # each add their failure instead of overwriting each other's snapshot.
    with tenant_write(row.makerspace_id):
        lock_makerspaces((row.makerspace_id,), role="write")
        current = BrowserAlertSubscription.objects.select_for_update().filter(pk=subscription.pk).first()
        if current is None:
            return
        if delivered:
            current.last_sent_at, current.failures = now, 0
        else:
            current.failures += 1
            if status in (404, 410) or current.failures >= MAX_FAILURES:
                current.revoked_at = now
        current.save(update_fields=["last_sent_at", "failures", "revoked_at"])
