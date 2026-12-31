"""Decision 2369: changing where the money goes never passes unnoticed.

The staff who manage payments are told who changed which provider's account, never a key. The notice rows and
the fan-out are ``sender_change_notice``'s (decision 2355); the row's own time is the "when".
"""

from functools import partial

from django.db import transaction
from django.utils.translation import gettext

from apps.integrations.sender_change_notice import _value, open_spaces, tell_spaces
from apps.payments import account_change_mail
from apps.payments.account_change_mail import DETAILS, PROVIDERS

SPACE_FIELDS = ("provider", "stripe_publishable_key", "stripe_secret_key", "stripe_webhook_secret",
                "razorpay_key_id", "razorpay_key_secret", "razorpay_webhook_secret", "connect_account_id")
CONNECT_FIELDS = ("stripe_publishable_key", "stripe_secret_key", "stripe_webhook_secret",
                  "stripe_connect_client_id")
BILLING_DETAILS = {"upi": ("upi_vpa", "upi_payee_name"), "instructions": ("payment_instructions",),
                   "footer": ("footer",)}
HOSTING_FIELDS = ("provider", "stripe_secret_key", "stripe_webhook_secret", "razorpay_key_id",
                  "razorpay_key_secret", "razorpay_webhook_secret")


def snapshot(row, fields):
    """Held in memory only, to see whether anything moved; secrets are compared in the clear."""
    return {field: _value(row, field) or "" for field in fields}


def _moved(before, row):
    after = snapshot(row, before)
    return [field for field in before if before[field] != after[field]]


def _message(who, provider):
    if provider in DETAILS:
        body = gettext("{who} changed {what} that members use to pay.")
        return gettext("Where payments go has changed"), body.format(who=who(), what=gettext(DETAILS[provider]))
    body = gettext("{who} changed the {provider} account or keys that payments go through.")
    return gettext("Where payments go has changed"), body.format(who=who(), provider=PROVIDERS[provider])


def _actor_name(actor):
    return lambda: getattr(actor, "display_name", "") or actor.get_username()


def _platform_team():
    return gettext("The platform team")


def _queue(spaces, who, provider, *, query, actor=None):
    """In the app and by mail (decision 2425): no switch or mute stops either."""
    by = "user" if actor is not None else "platform" if who is _platform_team else "stripe"
    account_change_mail.queue(query, actor, by, provider)
    transaction.on_commit(partial(tell_spaces, "payments", None, spaces=spaces,
                                  event="platform.payment_account_changed", required=True,
                                  message=partial(_message, who, provider)), robust=True)


def billing_snapshot(row):
    return {kind: tuple(getattr(row, field) or "" for field in fields) for kind, fields in BILLING_DETAILS.items()}


def billing_saved(before, row, actor):
    """The space's own UPI ID, payee name, instructions or bill footer (decision 2425)."""
    after = billing_snapshot(row)
    for kind in before:
        if before[kind] != after[kind]:
            space_account_changed(row.makerspace_id, actor, kind)


def space_account_changed(makerspace_id, actor, provider):
    """``actor`` is None when Stripe itself reports that the account was disconnected."""
    who = _actor_name(actor) if actor is not None else (lambda: "Stripe")
    query = {"pk": makerspace_id}
    _queue(open_spaces().filter(**query), who, provider, query=query, actor=actor)


def changed_providers(before, row):
    """Whose account or keys differ between a ``snapshot`` and ``row``."""
    moved = _moved(before, row)
    providers = [row.provider] if "provider" in moved else []
    providers += [key for key in ("stripe", "razorpay") if any(field.startswith(key) for field in moved)]
    providers += ["connect"] if "connect_account_id" in moved else []
    return list(dict.fromkeys(providers))


def space_settings_saved(before, row, actor):
    for provider in changed_providers(before, row):
        space_account_changed(row.makerspace_id, actor, provider)


def connect_platform_saved(before, row):
    if _moved(before, row):
        query = {"payment_settings__provider": "stripe", "payment_settings__connect_account_id__isnull": False}
        _queue(open_spaces().filter(**query), _platform_team, "connect", query=query)


def hosting_billing_saved(before, row):
    if _moved(before, row):
        query = {"hosting_plan_assignment__isnull": False}
        _queue(open_spaces().filter(**query), _platform_team, "hosting", query=query)
