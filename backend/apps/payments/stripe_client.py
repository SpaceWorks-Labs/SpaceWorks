"""Lazy Stripe integration helpers with no process-global credential mutation."""

from importlib import import_module

from apps.payments.models import MakerspacePaymentSettings
from apps.payments.provider_time import CONNECT_SECONDS, is_bounded, seconds_left
from apps.payments.resolution import PaymentSource, resolve_payment_source


class PaymentsUnavailable(Exception):
    """Raised when a payment operation cannot safely use Stripe."""


class StripeWebhookSignatureError(Exception):
    """Raised only when Stripe rejects a webhook signature."""


class StripeWebhookPayloadError(ValueError):
    """The provider envelope could not be decoded safely."""


def _stripe_module():
    return import_module("stripe")


#: One bound for every Stripe call: the SDK's own default waits 80 seconds and retries twice.
STRIPE_TIMEOUT_SECONDS = 20
STRIPE_NETWORK_RETRIES = 1


def new_client(api_key):
    """The only place a Stripe client is built, so no call is left without a timeout."""
    stripe = _stripe_module()
    options = {}
    requests_client = getattr(stripe, "RequestsClient", None)
    if requests_client is not None:  # absent only on a test double
        timeout = seconds_left(STRIPE_TIMEOUT_SECONDS, PaymentsUnavailable)
        if is_bounded():  # requests counts connecting and reading apart: together they stay inside the time left
            connect = min(CONNECT_SECONDS, timeout / 2)
            timeout = (connect, timeout - connect)
        options = {"http_client": requests_client(timeout=timeout),
                   "max_network_retries": 0 if is_bounded() else STRIPE_NETWORK_RETRIES}
    return stripe.StripeClient(api_key=api_key, **options)


def _source(makerspace_or_settings):
    if isinstance(makerspace_or_settings, PaymentSource):
        return makerspace_or_settings
    if hasattr(makerspace_or_settings, "get_stripe_secret_key"):
        payment_settings = makerspace_or_settings
        if not payment_settings.raw_credentials_configured:
            return None
        try:
            return PaymentSource(
                "raw",
                payment_settings.get_stripe_secret_key(),
                payment_settings.get_stripe_webhook_secret(),
                publishable_key=payment_settings.stripe_publishable_key,
            )
        except Exception:
            return None
    return resolve_payment_source(makerspace_or_settings)


def build_client(makerspace_or_settings):
    """Build a fresh client for this request without setting ``stripe.api_key``."""
    source = _source(makerspace_or_settings)
    if source is None or not source.secret_key:
        raise PaymentsUnavailable("Stripe is not configured for this makerspace.")
    return new_client(source.secret_key)


def create_checkout_session(
    makerspace_or_settings, *, idempotency_key=None, **params
):
    """Create a Checkout Session through a makerspace-specific client (for C.3)."""
    source = _source(makerspace_or_settings)
    if source is None:
        raise PaymentsUnavailable("Stripe is not configured for this makerspace.")
    options = {}
    if source.provider == "connect" and source.connected_account_id:
        options["stripe_account"] = source.connected_account_id
    if idempotency_key:
        options["idempotency_key"] = idempotency_key
    create = build_client(source).v1.checkout.sessions.create
    extra = {"options": options} if options else {}
    try:
        return create(params=params, **extra)
    except _stripe_module().IdempotencyError:
        # A page asked for before the update, whose answer never reached us, is held under this key without the
        # charge's metadata. The same key in that form returns that page; a new key could open a second one.
        before = _without_intent_metadata(params)
        if before is None:
            raise
        return create(params=before, **extra)


def _without_intent_metadata(params):
    """The request as it was sent before decision 2464, or None when this one does not differ from it."""
    intent = params.get("payment_intent_data") or {}
    if "metadata" not in intent:
        return None
    rest = {key: value for key, value in intent.items() if key != "metadata"}
    before = {key: value for key, value in params.items() if key != "payment_intent_data"}
    return {**before, "payment_intent_data": rest} if rest else before


def create_payment_intent(makerspace_or_settings, *, idempotency_key, **params):
    source = _source(makerspace_or_settings)
    if source is None:
        raise PaymentsUnavailable('Stripe is not configured for this makerspace.')
    options = {'idempotency_key': idempotency_key}
    if source.provider == 'connect' and source.connected_account_id:
        options['stripe_account'] = source.connected_account_id
    return build_client(source).v1.payment_intents.create(
        params=params,
        options=options,
    )


def create_refund(makerspace_or_settings, *, idempotency_key, **params):
    """Refund a captured PaymentIntent, fully or partially, exactly once per key."""
    source = _source(makerspace_or_settings)
    if source is None:
        raise PaymentsUnavailable('Stripe is not configured for this makerspace.')
    options = {'idempotency_key': idempotency_key}
    if source.provider == 'connect' and source.connected_account_id:
        options['stripe_account'] = source.connected_account_id
    return build_client(source).v1.refunds.create(params=params, options=options)


def retrieve_payment_intent(makerspace_or_settings, intent_id):
    source = _source(makerspace_or_settings)
    if source is None:
        raise PaymentsUnavailable('Stripe is not configured for this makerspace.')
    options = {}
    if source.provider == 'connect' and source.connected_account_id:
        options['stripe_account'] = source.connected_account_id
    return build_client(source).v1.payment_intents.retrieve(
        intent_id,
        params={'expand': ['latest_charge']},  # its time is when the money was committed
        **({'options': options} if options else {}),
    )


def cancel_payment_intent(makerspace_or_settings, intent_id):
    """Return whether Stripe authoritatively canceled the PaymentIntent."""
    try:
        source = _source(makerspace_or_settings)
        if source is None:
            return False
        options = (
            {"stripe_account": source.connected_account_id}
            if source.provider == "connect" and source.connected_account_id
            else None
        )
        intent = build_client(source).v1.payment_intents.cancel(
            intent_id, **({"options": options} if options else {})
        )
        status = intent.get("status") if isinstance(intent, dict) else intent.status
        return status == "canceled"
    except Exception:
        # Cancellation can race confirmation; retrieve before reporting failure.
        try:
            intent = retrieve_payment_intent(makerspace_or_settings, intent_id)
            status = intent.get("status") if isinstance(intent, dict) else intent.status
            return status == "canceled"
        except Exception:
            return False


def expire_checkout_session(makerspace_or_settings, session_id):
    """Return whether Stripe authoritatively expired the Checkout Session."""
    try:
        source = _source(makerspace_or_settings)
        if source is None:
            return False
        options = (
            {"stripe_account": source.connected_account_id}
            if source.provider == "connect" and source.connected_account_id
            else None
        )
        session = build_client(source).v1.checkout.sessions.expire(
            session_id, **({"options": options} if options else {})
        )
        status = session.get("status") if isinstance(session, dict) else session.status
        return status == "expired"
    except Exception:
        # Expiry can race natural closure; only an authoritative retrieve clears it.
        return checkout_session_is_closed(makerspace_or_settings, session_id)


def checkout_session_is_closed(makerspace_or_settings, session_id):
    """Return True only when Stripe authoritatively reports a closed session."""
    try:
        source = _source(makerspace_or_settings)
        if source is None:
            return False
        options = (
            {"stripe_account": source.connected_account_id}
            if source.provider == "connect" and source.connected_account_id
            else None
        )
        session = build_client(source).v1.checkout.sessions.retrieve(
            session_id, **({"options": options} if options else {})
        )
        status = session.get("status") if isinstance(session, dict) else session.status
        return status == "expired"
    except Exception:
        return False


def construct_event(payload, sig_header, webhook_secret):
    """Verify and parse a Stripe event without configuring a global API key."""
    if not webhook_secret:
        raise PaymentsUnavailable("Stripe webhook verification is not configured.")
    stripe = _stripe_module()
    try:
        return stripe.Webhook.construct_event(payload, sig_header, webhook_secret)
    except Exception as exc:
        signature_errors = tuple(
            error
            for error in (
                getattr(stripe, "SignatureVerificationError", None),
                getattr(getattr(stripe, "error", None), "SignatureVerificationError", None),
            )
            if isinstance(error, type) and issubclass(error, Exception)
        )
        if signature_errors and isinstance(exc, signature_errors):
            raise StripeWebhookSignatureError("Invalid Stripe webhook signature.") from exc
        if isinstance(exc, (AttributeError, KeyError)):
            raise StripeWebhookPayloadError("Invalid Stripe webhook payload.") from exc
        if isinstance(exc, TypeError):
            # The SDK compares signatures with compare_digest on str, which raises TypeError
            # for a non-ASCII header: reject it without leaking an SDK exception.
            raise StripeWebhookSignatureError("Invalid Stripe webhook signature.") from exc
        raise
