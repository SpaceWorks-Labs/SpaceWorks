"""Integration-health rollup, email/credential status and worker heartbeat."""

from datetime import UTC, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, Max, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.integrations.email_templates_registry import STREAMS
from apps.integrations.models import EmailLog
from apps.integrations.health_chat import (
    _delivery_needs_attention, _destinations_section, _failure_needs_attention, _legacy_channel_configured, _legacy_deliveries,
)


EMAIL_STALLED_MINUTES = 15
EMAIL_DEFERRED_MAX_HOURS = 50
WORKER_STALE_MINUTES = 10
WORKER_HEARTBEAT_CACHE_KEY = "integrations:celery_last_seen"


def record_worker_heartbeat():
    try:
        cache.set(WORKER_HEARTBEAT_CACHE_KEY, timezone.now().isoformat(), timeout=None)
    except Exception:
        return


def build_integration_health(makerspace):
    sections = {
        "email": _safe_section(lambda: _email_section(makerspace)),
        "deliveries_by_stream": _safe_section(lambda: _deliveries_by_stream_section(makerspace)),
        "smtp": _safe_section(lambda: _smtp_section(makerspace)),
        "telegram": _safe_section(lambda: _telegram_section(makerspace)),
        # Every chat channel, not just Telegram. Once credentials live on destinations,
        # a health centre that only knows the makerspace columns goes blind — and this is
        # the only surface where an operator learns a room's webhook was revoked.
        "chat_destinations": _safe_section(lambda: _destinations_section(makerspace)),
        "sms": _safe_section(_sms_section),
        "native_push": _safe_section(lambda: _push_section(makerspace)),
        "worker": _safe_section(_worker_section),
    }
    # Keep the rollup deliberately simple: failed/stalled email, stale worker,
    # or any unknown subsection means a manager should inspect the integration.
    status = "ok"
    if any(_section_needs_attention(section) for section in sections.values()):
        status = "warn"
    if any(section.get("status") == "error" for section in sections.values()):
        status = "error"
    return {"status": status, **sections}


def _safe_section(builder):
    try:
        return builder()
    except Exception as exc:
        return {"status": "unknown", "detail": type(exc).__name__}


def _mails(makerspace):
    """The rows the mail list shows: a count or a last failure must not tell more than the list (aud-security-3-r5 F3)."""
    from apps.makerspaces.guest_pass_invites import without_unknown_mail
    return without_unknown_mail(EmailLog.objects.filter(makerspace=makerspace))


def _email_section(makerspace):
    now = timezone.now()
    stalled_before = now - timedelta(minutes=EMAIL_STALLED_MINUTES)
    # Quiet-hours, digest and backed-off mail waits on purpose; it has not stalled.
    # A digest then quiet hours is two days at most; deferring again touches the row (B13-r2 F6).
    waiting = (Q(error__startswith="deferred:", updated_at__gt=now - timedelta(hours=EMAIL_DEFERRED_MAX_HOURS))
               | Q(email_retry_at__gt=now))
    counts = _mails(makerspace).aggregate(
        total=Count("id"),
        pending=Count("id", filter=Q(status=EmailLog.Status.PENDING)),
        sent=Count("id", filter=Q(status=EmailLog.Status.SENT)),
        last_sent_at=Max(Coalesce("sent_at", "updated_at"), filter=Q(status=EmailLog.Status.SENT)),
        failed=Count("id", filter=Q(status=EmailLog.Status.FAILED)),
        stalled=Count(
            "id",
            filter=Q(status=EmailLog.Status.PENDING, created_at__lt=stalled_before) & ~waiting,
        ),
    )
    last_failure = (
        _mails(makerspace).filter(status=EmailLog.Status.FAILED)
        .order_by("-created_at")
        .values("created_at", "subject", "error", "stream")
        .first()
    )
    last_sent_at = counts.pop("last_sent_at")
    failure_active = last_failure is not None and _failure_needs_attention(last_failure["created_at"], last_sent_at)
    if last_failure is not None:
        last_failure["error"] = (last_failure.get("error") or "")[:200]
    return {
        **counts,
        "last_sent_at": last_sent_at,  # for the platform checks; the screen's serializer leaves it out
        "last_failure": last_failure,
        "status": "warn" if failure_active or counts["stalled"] else "ok",
    }


def _deliveries_by_stream_section(makerspace):
    latest_rows = (
        _mails(makerspace).filter(status=EmailLog.Status.SENT)
        .values("stream")
        .annotate(last_sent_at=Max("sent_at"))
    )
    latest_by_stream = {row["stream"]: row["last_sent_at"] for row in latest_rows}
    return {
        "status": "ok",
        **{stream: latest_by_stream.get(stream) for stream in sorted(STREAMS)},
    }


def _smtp_section(makerspace):
    from apps.integrations.email import platform_email_configured
    from .mail_providers.selection import stored_config
    try:
        selected = stored_config(makerspace, tenant=True)
        if selected is not None and selected.provider == "smtp" and makerspace.smtp_password:
            makerspace.get_smtp_password()  # an unreadable tenant secret is a warning, not "ok"
        from .space_smtp_gate import own_smtp_in_use, smtp_verified
        # An own SMTP account that has not passed its test sends nothing (parity E-B8): mail is on the platform path.
        own = own_smtp_in_use(makerspace)
        # STARTTLS and SSL both off: the mail and the password cross the network in clear text.
        clear = own and not (makerspace.smtp_use_tls or makerspace.smtp_use_ssl)
        flags = {"encrypted": not clear} if own else {}
        if own and not smtp_verified(makerspace):
            return {"status": "warn", "configured": platform_email_configured(), "provider": "platform",
                    "smtp_verified": False, **flags}
        return {"status": "warn" if clear else "ok",
                "configured": selected is not None or platform_email_configured(),
                "provider": selected.provider if selected else "platform", **flags}
    except Exception:
        return {"status": "warn", "configured": False}


def _sms_section():
    from apps.integrations.sms import sms_configured

    return {"status": "ok", "configured": sms_configured()}


def _push_section(makerspace):
    from apps.integrations.push import push_configured
    from apps.makerspaces.platform import feature_enabled

    state = _legacy_deliveries(makerspace, {"native_push": push_configured()})["native_push"]
    return {
        **state, "enabled": feature_enabled(makerspace, "mobile.push"),
        "status": "warn" if _delivery_needs_attention(state) else "ok",
    }


def _telegram_section(makerspace):
    return {
        "status": "ok",
        "configured": _legacy_channel_configured(makerspace, "telegram"),
    }


def _worker_section():
    from .worker_liveness import worker_liveness

    eager = bool(settings.CELERY_TASK_ALWAYS_EAGER)
    broker_configured = bool(settings.CELERY_BROKER_URL and not eager)
    worker = worker_liveness()
    last_seen = worker["last_seen_at"]
    last_seen = last_seen.isoformat() if last_seen is not None else cache.get(WORKER_HEARTBEAT_CACHE_KEY)
    parsed_last_seen = _parse_cached_datetime(last_seen)
    stale = False
    if broker_configured:
        stale = worker["state"] == "stale" or parsed_last_seen is None or parsed_last_seen < (
            timezone.now() - timedelta(minutes=WORKER_STALE_MINUTES)
        )
    return {
        "status": "warn" if stale else "ok",
        "broker_configured": broker_configured,
        "eager": eager,
        "last_seen": last_seen,
        "stale": stale,
    }


def _parse_cached_datetime(value):
    if not value:
        return None
    if hasattr(value, "tzinfo"):
        parsed = value
    else:
        parsed = parse_datetime(str(value))
    if parsed is None:
        return None
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone=UTC)
    return parsed


def _section_needs_attention(section):
    return section.get("status") in {"warn", "unknown", "error"}
