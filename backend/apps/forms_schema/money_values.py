"""Integer minor-unit values; the core Payments registry owns currency support."""
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.utils.translation import gettext
from .profile_fields import ProfileValueError
from apps.constants import MAX_SAFE_JSON_INTEGER


def currency(value):
    try:
        from apps.payments.currencies import normalize_supported_currency
    except ImportError as exc:
        raise ImproperlyConfigured("Install the shared supported-currency contract.") from exc
    try:
        return normalize_supported_currency(value)
    except (ValueError, TypeError, ValidationError) as exc:
        raise ProfileValueError(gettext("Choose a currency from the list.")) from exc


def money_schema(raw):
    if (not isinstance(raw, dict) or set(raw) - {"currencies", "min_minor", "max_minor"}
            or not isinstance(raw.get("currencies"), list) or not 1 <= len(raw["currencies"]) <= 100):
        raise ProfileValueError("Configure supported currencies and integer minor-unit bounds.")
    currencies = [currency(item) for item in raw["currencies"]]
    low, high = raw.get("min_minor", 0), raw.get("max_minor", MAX_SAFE_JSON_INTEGER)
    if (len(currencies) != len(set(currencies)) or type(low) is not int or type(high) is not int
            or not 0 <= low <= high <= MAX_SAFE_JSON_INTEGER):
        raise ProfileValueError("Use unique currencies and ordered nonnegative integer bounds.")
    return {"currencies": currencies, "min_minor": low, "max_minor": high}


def _amount_refusal(config, code):
    from decimal import Decimal
    from apps.payments.currencies import supported_minor_unit_exponent

    def shown(minor):
        return f"{Decimal(minor).scaleb(-supported_minor_unit_exponent(code)):f} {code}"

    if config["max_minor"] == MAX_SAFE_JSON_INTEGER:  # no upper limit was set
        return gettext("Enter an amount of at least %(low)s.") % {"low": shown(config["min_minor"])}
    return gettext("Enter an amount between %(low)s and %(high)s.") % {
        "low": shown(config["min_minor"]), "high": shown(config["max_minor"])}


def normalize_money(question, value):
    if not isinstance(value, dict) or set(value) != {"amount_minor", "currency"}:
        raise ProfileValueError(gettext("Enter an amount and choose its currency."))
    config, amount = question["money"], value["amount_minor"]
    code = currency(value["currency"])
    if type(amount) is not int or not config["min_minor"] <= amount <= config["max_minor"]:
        raise ProfileValueError(gettext("Check the amount."), fields={"amount_minor": [_amount_refusal(config, code)]})
    if code not in config["currencies"]:
        raise ProfileValueError(gettext("Choose a currency from the list."),
                                fields={"currency": [gettext("Choose a currency from the list.")]})
    return {"amount_minor": amount, "currency": code}
