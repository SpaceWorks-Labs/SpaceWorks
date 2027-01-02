"""One outbound send to one technician over one channel (#128 C-4). Never raises.

Email always (the space's mail, recorded in the email log). Telegram, WhatsApp and SMS
only with that channel's recorded opt-in, only while the space's module for it is on
(SMS needs the `sms` module), and only through the space's own configured sender.
WhatsApp is template-only: it sends the Meta template the space bound to
`maintenance / repair_dispatched / staff`. Every message is plain text -- no buttons,
nothing to act on (chat is never a decision surface).
"""

import logging
from dataclasses import dataclass
from types import SimpleNamespace

from django.db import transaction

from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.platform import module_enabled

logger = logging.getLogger(__name__)
MAIL_SOURCE = "maintenance.repair_dispatch"
# Mail errors after which the server may still have taken the message (`sanitize_email_error` keeps the class name).
_MAIL_TIMEOUTS = tuple(f"email_delivery_failed:{name}" for name in (
    "TimeoutError", "timeout", "ReadTimeout", "ReadTimeoutError", "SMTPServerDisconnected"))


@dataclass(frozen=True)
class Outcome:
    delivered: bool
    failure_code: str = ""
    message_id: str = ""
    queued: bool = False  # accepted by the mail outbox, which reports the final answer later
    unconfirmed: bool = False  # it left, but no answer came back: it may have arrived


def status_of(outcome):
    """The dispatch row's status; "sending" is shown to staff as "Not confirmed"."""
    return ("delivered" if outcome.delivered else "queued" if outcome.queued
            else "sending" if outcome.unconfirmed else "failed")


def consented(contact, channel):
    if channel == "email":
        return bool(contact.email or getattr(contact.person, "email", ""))
    if channel == "telegram":
        return bool(contact.telegram_opted_in_at and contact.telegram_chat_id)
    return channel in ("whatsapp", "sms") and bool(getattr(contact, f"{channel}_opted_in_at") and contact.phone)


def _mail_outcome(log):
    from apps.integrations.transient_mail import accepted
    if log.status == log.Status.SENT:
        return Outcome(True, "", f"email:{log.pk}")
    if accepted(log):  # the mail leaves after commit: waiting is not a failure
        return Outcome(False, "", f"email:{log.pk}", queued=True)
    if log.error in _MAIL_TIMEOUTS:
        return Outcome(False, "email_timeout", f"email:{log.pk}", unconfirmed=True)
    return Outcome(False, "email_not_sent", f"email:{log.pk}")


def _email(space, contact, subject, text, dispatch_id=None):
    from apps.integrations.dispatch import dispatch_email
    to = contact.email or getattr(contact.person, "email", "")
    return _mail_outcome(dispatch_email(
        to_email=to, subject=subject[:200], text_body=text, makerspace=space, stream="maintenance",
        event="repair_dispatched", audience="staff", feature="maintenance", recipient_id=contact.person_id,
        source_kind=MAIL_SOURCE if dispatch_id else "", source_id=dispatch_id))


def _mail_finished(log):
    """The mail outbox knows the answer (a later retry included): put it on the technician's row."""
    from apps.maintenance.models import TechnicianDispatch
    if log.status not in (log.Status.SENT, log.Status.FAILED, log.Status.SKIPPED):
        return
    outcome = _mail_outcome(log)
    with transaction.atomic():
        lock_makerspaces((log.makerspace_id,), role="write")
        TechnicianDispatch.objects.filter(
            pk=log.source_id, channel="email", issue__makerspace_id=log.makerspace_id,
        ).update(status=status_of(outcome), failure_code=outcome.failure_code, provider_message_id=outcome.message_id)


def register_mail():
    from apps.integrations.delivery_sources import DeliverySource, register
    # Its own mail, never folded into a daily digest: a summary has no per-send answer to report back.
    register(MAIL_SOURCE, DeliverySource(prepare=_mail_ready, finished=_mail_finished, digestible=False))


def _mail_ready(log):
    return True  # the stored text is final; consent and state were checked when the row was claimed


def _telegram(space, contact, text):
    from apps.integrations.telegram import TelegramDeliveryError, send_message
    if not module_enabled(space, "telegram"):
        return Outcome(False, "telegram_off")
    try:
        sent = send_message(space, text, SimpleNamespace(telegram_chat_id=contact.telegram_chat_id, pk=None))
    except TelegramDeliveryError as error:
        return Outcome(False, "telegram_timeout" if error.ambiguous else "telegram_failed", unconfirmed=error.ambiguous)
    return Outcome(True) if sent else Outcome(False, "telegram_unconfigured")


def _messaging(space, contact, channel, text, reference):
    from apps.integrations.messaging.resolver import resolve_sender
    from apps.integrations.messaging.transport import send_message
    if not module_enabled(space, channel):
        return Outcome(False, f"{channel}_off")
    sender = resolve_sender(space, channel)
    if sender is None:
        return Outcome(False, f"{channel}_unconfigured")
    phone = contact.phone.strip()
    if channel == "sms":
        result = send_message(sender, to=phone, delivery_id=reference, body=text[:1500])
    else:
        from apps.integrations.messaging.templates import binding_for
        binding = binding_for(space, sender, "maintenance", "repair_dispatched", "staff")
        if binding is None:
            return Outcome(False, "whatsapp_template_missing")
        values = {"makerspace.name": space.name}
        result = send_message(sender, to=phone.lstrip("+"), delivery_id=reference,
                              template_name=binding.template_name, language=binding.language,
                              parameters=[str(values.get(key, "")) for key in binding.parameters])
    if result.message_id:
        return Outcome(True, "", result.message_id[:255])
    # A server error without a reason of its own can follow a message the provider did take.
    unsure = result.ambiguous or result.error_code.startswith("http_5")
    return Outcome(False, (result.error_code or "send_failed")[:64], unconfirmed=unsure)


def send(space, contact, channel, subject, text, reference, *, dispatch_id=None):
    try:
        if channel == "email":
            return _email(space, contact, subject, text, dispatch_id)
        if channel == "telegram":
            return _telegram(space, contact, text)
        return _messaging(space, contact, channel, text, reference)
    except Exception as exc:  # a provider failure is a recorded failed send, never a 500
        logger.warning("repairs_dispatch_failed", extra={"makerspace_id": space.pk, "channel": channel,
                                                         "error_class": type(exc).__name__})
        return Outcome(False, "send_error")
