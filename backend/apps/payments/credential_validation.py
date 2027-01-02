import re

from cryptography.fernet import InvalidToken
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import transaction

from apps.payments import account_change_notice
from apps.payments.provider_settings import (
    RAZORPAY_CREDENTIAL_FIELDS, validate_provider_change, validate_razorpay_rotation,
)


RAW_CREDENTIAL_FIELDS = ("stripe_secret_key", "stripe_webhook_secret")
MAKERSPACE_CREDENTIAL_FIELDS = (
    "stripe_publishable_key", *RAW_CREDENTIAL_FIELDS, *RAZORPAY_CREDENTIAL_FIELDS,
)
PENDING_RAW_CREDENTIAL_ERROR = (
    "Cannot change raw Stripe credentials while raw Stripe sessions are pending."
)
PENDING_CONNECT_CREDENTIAL_ERROR = (
    "Cannot change platform Stripe credentials while Connect sessions are pending."
)


def validate_makerspace_credential_changes(payment_settings, changes, *, locked=False):
    """Local format/rail checks. ``locked``: the write path, which refuses every page still open."""
    errors = {}
    key_id = changes.get("razorpay_key_id", "")
    if key_id and not re.fullmatch(r"rzp_(test|live)_[A-Za-z0-9]+", key_id):
        errors["razorpay_key_id"] = "Enter a valid Razorpay API key ID."
    secret = changes.get("razorpay_key_secret", "")
    if secret and not re.fullmatch(r"[A-Za-z0-9_-]+", secret):
        errors["razorpay_key_secret"] = "Enter a valid Razorpay API key secret."
    webhook = changes.get("razorpay_webhook_secret", "")
    if webhook and (
        not webhook.strip() or webhook.startswith("fernet:") or any(ord(c) < 32 for c in webhook)
    ):
        errors["razorpay_webhook_secret"] = "Enter a valid webhook signing secret."
    if errors:
        raise ValidationError(errors)
    validate_provider_change(payment_settings, changes)
    validate_razorpay_rotation(payment_settings, changes)
    validate_raw_credential_changes(payment_settings, changes, locked=locked)


def changed_credentials(stored, changes):
    """The Stripe secrets in ``changes`` that differ from the stored ones; an unreadable one always does."""
    changed_fields = []
    for field in RAW_CREDENTIAL_FIELDS:
        if field not in changes:
            continue
        try:
            current_value = getattr(stored, f"get_{field}")()
        except Exception:
            current_value = None
        if changes[field] != current_value:
            changed_fields.append(field)
    return changed_fields


def validate_raw_credential_changes(payment_settings, changes, *, locked=False):
    """Reject supplied raw credential mutations that would strand pending sessions."""
    if payment_settings is None or not payment_settings.pk:
        return

    changed_fields = changed_credentials(payment_settings, changes)
    if not changed_fields:
        return

    from apps.payments.models import Payment

    if _pending_stripe_intents_exist(
        provider=Payment.StripeProvider.RAW, makerspace=payment_settings.makerspace,
    ):
        raise ValidationError(
            {field: PENDING_RAW_CREDENTIAL_ERROR for field in changed_fields}
        )
    # Local on purpose: `closed_sessions.release` asked Stripe before any lock was taken.
    sessions = open_sessions(Payment.StripeProvider.RAW, payment_settings.makerspace_id)
    if not locked:
        sessions = sessions.filter(status=Payment.Status.PENDING)
    if sessions.exists():
        raise ValidationError(
            {field: PENDING_RAW_CREDENTIAL_ERROR for field in changed_fields}
        )


def raw_credential_is_unreadable(payment_settings, field):
    if payment_settings is None or not payment_settings.pk:
        return False
    try:
        getattr(payment_settings, f"get_{field}")()
    except (ImproperlyConfigured, InvalidToken):
        return True
    return False


def update_payment_settings(payment_settings, changes, *, actor=None, confirm_reprice=False):
    """Validate and persist settings while holding the checkout coordination lock."""
    from apps.core.lock_order import lock_makerspaces
    from apps.payments.models import MakerspacePaymentSettings

    with transaction.atomic():
        lock_makerspaces((payment_settings.makerspace_id,), role="write")
        if payment_settings.pk:
            # Lock order matches checkout: settings first, then any Payment query.
            # Holding this row through validation and save closes the gap where a
            # checkout session could otherwise appear before credential commit.
            locked = (
                MakerspacePaymentSettings.objects.select_for_update(of=("self",))
                .select_related("makerspace")
                .get(pk=payment_settings.pk, makerspace_id=payment_settings.makerspace_id)
            )
        else:
            locked = payment_settings
        validate_makerspace_credential_changes(locked, changes, locked=True)
        before = account_change_notice.snapshot(locked, account_change_notice.SPACE_FIELDS)
        if "default_currency" in changes:
            from apps.payments.currency_change import confirm_currency_change

            confirm_currency_change(actor, locked.makerspace, locked.default_currency,
                                    changes["default_currency"], confirm_reprice)
        for field, value in changes.items():
            setter = getattr(locked, f"set_{field}", None)
            if field in MAKERSPACE_CREDENTIAL_FIELDS and setter is not None:
                setter(value)
            else:
                setattr(locked, field, value)
        locked.save()
        account_change_notice.space_settings_saved(before, locked, actor)
        return locked


def open_sessions(provider, makerspace_id=None):
    """Hosted Stripe pages nobody has confirmed closed; a page paid online cannot be paid again."""
    from apps.payments.models import Payment

    sessions = Payment.objects.filter(
        provider=Payment.Provider.STRIPE,
        stripe_provider=provider,
        stripe_checkout_session_id__isnull=False,
        stripe_checkout_session_expired_at__isnull=True,
    ).exclude(status=Payment.Status.PAID_ONLINE)
    return sessions if makerspace_id is None else sessions.filter(makerspace_id=makerspace_id)


def _pending_stripe_intents_exist(*, provider, makerspace=None):
    """Native PaymentIntents have no hosted session to inspect for closure.

    The update path holds the same settings lock as native issuance, so rotating
    a key cannot race a newly created intent. Boundary validation also uses this
    local check. A bare debt has no handle and is safe.
    """
    from apps.payments.models import Payment

    payments = Payment.objects.filter(
        provider=Payment.Provider.STRIPE,
        stripe_provider=provider,
        status=Payment.Status.PENDING,
        stripe_payment_intent_id__isnull=False,
        stripe_checkout_session_expired_at__isnull=True,
    )
    if makerspace is not None:
        payments = payments.filter(makerspace=makerspace)
    return payments.exists()


def validate_platform_credential_changes(platform_settings, changes, *, locked=False):
    """Reject platform credential mutations that would strand Connect sessions."""
    changed_fields = changed_credentials(platform_settings, changes)
    if not changed_fields:
        return

    from apps.payments.models import Payment

    if _pending_stripe_intents_exist(provider=Payment.StripeProvider.CONNECT):
        raise ValidationError(
            {field: PENDING_CONNECT_CREDENTIAL_ERROR for field in changed_fields}
        )
    sessions = open_sessions(Payment.StripeProvider.CONNECT)
    if not locked:
        sessions = sessions.filter(status=Payment.Status.PENDING)
    if sessions.exists():
        raise ValidationError(
            {field: PENDING_CONNECT_CREDENTIAL_ERROR for field in changed_fields}
        )


def update_platform_payment_settings(platform_settings, changes):
    """Lock, validate, encrypt, and persist the singleton platform settings row."""
    from apps.payments.models import PlatformStripeConnectSettings

    with transaction.atomic():
        PlatformStripeConnectSettings.objects.get_or_create(pk=1)
        locked = PlatformStripeConnectSettings.objects.select_for_update().get(pk=1)
        credential_changes = {
            field: changes[field] for field in RAW_CREDENTIAL_FIELDS if field in changes
        }
        validate_platform_credential_changes(locked, credential_changes, locked=True)
        before = account_change_notice.snapshot(locked, account_change_notice.CONNECT_FIELDS)
        for field, value in changes.items():
            setter = getattr(locked, f"set_{field}", None)
            if field in RAW_CREDENTIAL_FIELDS and setter is not None:
                setter(value)
            else:
                setattr(locked, field, value)
        locked.save()
        account_change_notice.connect_platform_saved(before, locked)
        return locked
