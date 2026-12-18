"""Claims are short transactions. Network I/O runs after their locks are released."""
from functools import partial

from django.conf import settings
from django.db import IntegrityError, transaction

from .models_contract import NotificationDelivery as Delivery
from .notification_callbacks import apply_callback  # noqa: F401
from .notification_delivery_claim import (  # noqa: F401
    PreparationInterrupted, claim, claimed_before_cutoff, defer_before_claim, finish_outgoing_attempt, finish_skipped,
    locked_whatsapp_envelope, matches_outgoing_claim, outgoing_attempt, preparation_exhausted,
    prepare_claimed_whatsapp, release_unsubmitted_probe, retains_callback_identity,
)
from .notification_delivery_result import record_result
from .notification_providers import ProviderResult, provider_for
from .notification_resolution import eligible, resolve, target_eligible
from .notification_cutover import guarded, state as cutover_state
from .notification_locale import recipient_locale
from .notification_wa_dispatch import track_message_dispatch
from apps.operations.cloud_jobs import bounded
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost

SUCCESS = {"accepted", "sent", "delivered", "read"}
RANK = {"held": 0, "retrying": 0, "accepted": 1, "sent": 2, "failed": 3, "skipped": 3, "delivered": 4, "read": 5}


@guarded()
def ensure_deliveries(envelope, *, fallback=False):
    if cutover_state().route != "canonical":
        return envelope.deliveries.all()
    from .notification_direct_mail import reserve_deliveries
    return reserve_deliveries(envelope, fallback=fallback)


def _ensure_deliveries(envelope, *, fallback=False, allow_email=True):
    if envelope.source_kind == "migration.history":
        return envelope.deliveries.all()
    from .models_contract import NotificationEnvelope
    from .reminder_routing import is_single_route, lock_delivery_envelopes
    envelopes = NotificationEnvelope.objects.filter(pk=envelope.pk, makerspace_id=envelope.makerspace_id)
    lock_delivery_envelopes(envelopes=envelopes, makerspace_ids=(envelope.makerspace_id,))
    envelope = envelopes.get()
    single_route = is_single_route(envelope)
    targets = resolve(envelope, fallback=fallback)
    for target in targets:
        if (fallback and target.channel != "email") or (target.channel == "email" and not allow_email):
            continue
        if envelope.deliveries.filter(channel=target.channel).exists():
            # Reconnecting installs a NEW personal identity. An old private intent
            # must never silently acquire that endpoint on a retry or release.
            continue
        endpoint = target.endpoint
        config = endpoint.configuration if endpoint else None
        sender = None
        if target.channel == "sms":
            from .models_endpoints import ChannelConfiguration
            from .notification_sender import sms_sender
            config = ChannelConfiguration.objects.get(makerspace=envelope.makerspace, channel="sms")
            sender = sms_sender(config)
        elif target.channel == "whatsapp" and config is not None:
            # Stamp the real source AT ENQUEUE so a queued platform WhatsApp counts toward the limit.
            from .notification_sender import canonical_sender
            try:
                sender = canonical_sender(envelope.makerspace, "whatsapp")
            except Exception:
                sender = None
        from .notification_sender import configuration_sender_key
        from .messaging.protections import recipient_hash
        # A routed reminder sends ONE message: the partial unique index lets only one live leg exist.
        routed = target.channel != "in_app" and single_route
        try:
            with transaction.atomic():
                Delivery.objects.get_or_create(envelope=envelope, channel=target.channel, defaults={
                "single_route": routed,
                "target_key": f"endpoint:{endpoint.pk}" if endpoint else target.channel,
                "makerspace": envelope.makerspace, "endpoint": endpoint,
                "provider": config.provider if config else "builtin",
                "integration_generation": config.generation if config else 0,
                "integration_identity": config.integration_identity if config else "",
                "sender_key": sender.sender_key if sender else configuration_sender_key(config) if config and target.channel == "whatsapp" else "",
                "provider_source": sender.provider_source if sender else "own" if config else "",
                "credential_version": config.credential_version if config else 0,
                "recipient_phone_hash": recipient_hash("phone", envelope.recipient.phone_e164 if target.channel == "sms" else endpoint.destination)
                    if target.channel in {"sms", "whatsapp"} else "",
            })
        except (IntegrityError, Delivery.DoesNotExist):
            continue
    return envelope.deliveries.all()


@guarded(sending=True)
def send(delivery_id):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    tenant_id = Delivery.objects.filter(pk=delivery_id).values_list("makerspace_id", flat=True).first()
    if tenant_id is None:
        return
    with boundary_tenant_write(tenant_id), recipient_locale(delivery_id, tenant_id):
        return _send(delivery_id)


def _send(delivery_id):
    bounded.check()
    if defer_before_claim(delivery_id):
        return
    row = claim(delivery_id)
    if row is None:
        return
    with track_message_dispatch() as dispatch:
        result = _send_claim(row, dispatch)
    if result is not None:
        return record_result(row, result)


def _skip_reason(row, envelope):
    # Resolve again: preference withdrawal and integration rotation invalidate a queue.
    other = envelope.deliveries.exclude(channel="email")
    fallback = (other.exists() and not other.filter(state__in=SUCCESS).exists()
                and not other.filter(state__in=["retrying", "held"]).exists())
    targets = resolve(envelope, fallback=fallback)
    selected = any(t.channel == row.channel and getattr(t.endpoint, "pk", None) == row.endpoint_id for t in targets)
    if not selected or not eligible(envelope) or not target_eligible(envelope, row.channel, row.endpoint):
        return "live_eligibility_changed"
    if row.endpoint_id and (row.integration_generation != row.endpoint.integration_generation
                           or row.integration_identity != row.endpoint.integration_identity):
        return "integration_changed"
    return ""


def _check_message_still_needed(row):
    if Delivery.objects.filter(pk=row.pk, makerspace_id=row.makerspace_id, state__in={"delivered", "read"}).exists():
        raise PreparationInterrupted


def _send_claim(row, dispatch):
    from .messaging.legacy_probe import ProbeDeadlineExpired, WHATSAPP_PROBE_DEADLINE, assert_before_cutoff

    whatsapp = row.channel == "whatsapp"
    if not whatsapp:
        skip_reason = _skip_reason(row, row.envelope)
        if skip_reason:
            finish_skipped(row.pk, skip_reason)
            return
    generic_provider_started = False
    result = None
    try:
        envelope = row.envelope
        if whatsapp:
            if not claimed_before_cutoff(row):
                raise ProbeDeadlineExpired
            skip_reason = _skip_reason(row, envelope)
            if skip_reason:
                result = ProviderResult(False, error_code=skip_reason, dispatched=False)
                return result
        needs_probe_deadline = whatsapp and WHATSAPP_PROBE_DEADLINE not in envelope.routing_snapshot
        if needs_probe_deadline and not prepare_claimed_whatsapp(row):
            return
        from .notification_sources import render
        rendered = render(envelope)
        from .reminder_wording import apply_wording
        rendered = apply_wording(envelope, row.channel, rendered)
        if row.channel not in {"in_app", "native_push"}:
            from .notification_links import external_links
            rendered = external_links(envelope.makerspace, rendered)
        if whatsapp:
            if not needs_probe_deadline and not prepare_claimed_whatsapp(row):
                return
            from .notification_resolution import whatsapp_template
            template = whatsapp_template(row)
            from .notification_wa_window import in_session_window
            in_window = in_session_window(row.endpoint)
            if not in_window and template is None and envelope.source_kind != "payments.document":
                result = ProviderResult(False, error_code="template_required", dispatched=False)
                return result
            rendered["whatsapp_template"] = ({"name": template.template_name, "variables": template.variables,
                                               "locale": template.locale} if template else None)
        from .notification_builtin import send_builtin
        from .notification_quotas import reserve
        bounded.check()
        if not reserve(row):
            result = ProviderResult(False, error_code="quota_exceeded", dispatched=False)
        elif row.channel == "sms":
            from .notification_addressed import send_sms
            result = send_sms(row)
        elif row.endpoint_id:
            provider = provider_for(row.endpoint.configuration)
            if provider:
                from .notification_document_dispatch import send_document
                bounded.check()
                outgoing = outgoing_attempt(row)
                if outgoing is None:
                    envelope.refresh_from_db(fields=["routing_snapshot"])
                    assert_before_cutoff(envelope.routing_snapshot.get(WHATSAPP_PROBE_DEADLINE))
                    raise PreparationInterrupted
                generic_provider_started = not whatsapp
                if whatsapp:
                    dispatch.before_submit = partial(_check_message_still_needed, row)
                result = send_document(provider, outgoing, rendered)
            else:
                result = ProviderResult(False, error_code="not_configured", dispatched=False)
        else:
            bounded.check()
            result = send_builtin(row, rendered)
    except (BudgetExpired, GuardLost):
        raise
    except ProbeDeadlineExpired:
        result = ProviderResult(False, error_code="identity_unconfirmed", dispatched=False)
    except Exception as exc:
        dispatched = dispatch.dispatched if whatsapp else generic_provider_started
        timed_out = isinstance(exc, TimeoutError) or type(exc).__name__ in {
            "Timeout", "ReadTimeout", "ConnectTimeout", "ReadTimeoutError",
        }
        ambiguous = dispatched if whatsapp else timed_out
        if not whatsapp and (row.channel in {"telegram", "slack", "mattermost", "discord"} or (
                getattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full") == "free" and row.channel != "email")):
            # Only explicit provider results prove a definite rejection. An
            # unexpected transport exception may follow remote acceptance.
            ambiguous = True
        result = ProviderResult(False, retryable=True, error_code="timeout" if timed_out or ambiguous else "provider_error",
                                ambiguous=ambiguous, dispatched=dispatched)
    finally:
        if result is None and whatsapp and not dispatch.dispatched:
            release_unsubmitted_probe(row)
    return result


def fallback_if_exhausted(envelope):
    if envelope.source_kind == "migration.history":
        return
    from .reminder_routing import exhausted, is_single_route
    if is_single_route(envelope):
        # One message per reminder: the NEXT channel opens only after every opened leg ended dead.
        if exhausted(envelope):
            ensure_deliveries(envelope)
        return
    rows = envelope.deliveries.exclude(channel="email")
    if not rows.filter(state__in=SUCCESS).exists() and not rows.filter(state__in=["retrying", "held"]).exists():
        ensure_deliveries(envelope, fallback=True)
