"""Primitive answer normalization. No workflow, profile write or key access."""
import re
from datetime import date
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.utils.translation import gettext, ngettext
from .legacy import _canonical_number
from .profile_fields import (
    ProfileValueError, emergency_contact, https_url, normalize_dob,
    normalize_phone, normalize_profile_value, text,
)


def unanswered(value):
    return value is None or value == {} or (isinstance(value, str) and not value.strip())


def answer_display(question, value):
    """Readable choices from the same revision that validated the stored answer."""
    kind = question["type"]
    if kind in {"single_choice", "multi_choice", "dropdown"} and isinstance(value, dict):
        selected = value.get("option_ids") or [value.get("option_id")]
        other = value.get("other_text") or value.get("text")
        labels = []
        for option in question.get("options", []):
            if option["id"] in selected:
                labels.append(gettext("{option}: {answer}").format(option=option["label"], answer=other)
                              if option.get("other") and other else option["label"])
        return {"display_labels": labels}
    if kind in {"grid_single", "grid_multi"} and isinstance(value, dict):
        grid = question["grid"]
        labels = []
        for row in grid["rows"]:
            picked = value.get(row["id"])
            selected = picked if isinstance(picked, list) else [picked]
            columns = [column["label"] for column in grid["columns"] if column["id"] in selected]
            if columns:
                labels.append(gettext("{row}: {columns}").format(row=row["label"], columns=", ".join(columns)))
        return {"display_labels": labels}
    return {}


def _count_refusal(low, high):
    if low == high:
        return ngettext("Choose exactly %(count)s option.", "Choose exactly %(count)s options.", low) % {"count": low}
    if not low:
        return ngettext("Choose at most %(count)s option.", "Choose at most %(count)s options.", high) % {"count": high}
    return gettext("Choose between %(low)s and %(high)s options.") % {"low": low, "high": high}


def _range_refusal(low, high):
    if low is None:
        return gettext("Enter a number up to %(high)s.") % {"high": high}
    if high is None:
        return gettext("Enter a number from %(low)s upwards.") % {"low": low}
    return gettext("Enter a number between %(low)s and %(high)s.") % {"low": low, "high": high}


def choice_answer(question, raw):
    multi = question["type"] == "multi_choice"
    text_key = "other_text" if multi else "text"
    keys = {"option_ids", text_key} if multi else {"option_id", text_key}
    if not isinstance(raw, dict) or set(raw) - keys or ("option_ids" if multi else "option_id") not in raw:
        raise ProfileValueError(gettext("Choose one of the listed options."))
    selected = raw["option_ids"] if multi else [raw["option_id"]]
    options = {item["id"]: item for item in question["options"]}
    if (not isinstance(selected, list) or any(not isinstance(item, str) for item in selected)
            or len(selected) != len(set(selected)) or any(item not in options for item in selected)):
        raise ProfileValueError(gettext("Choose from the listed options, each one only once."))
    bounds = question["bounds"]
    if multi and not bounds.get("min_selections", 0) <= len(selected) <= bounds.get("max_selections", len(options)):
        raise ProfileValueError(_count_refusal(bounds.get("min_selections", 0), bounds.get("max_selections", len(options))))
    other = any(options[item].get("other", False) for item in selected)
    result = {"option_ids": [key for key in options if key in selected]} if multi else {"option_id": selected[0]}
    if other:
        result[text_key] = text(raw.get(text_key), bounds.get("other_max_length", 300))
    elif text_key in raw:
        raise ProfileValueError(gettext("Choose Other before you type your own answer."))
    return result


def normalize_answer(question, value):
    kind, bounds = question["type"], question["bounds"]
    if kind == "money":
        from .money_values import normalize_money
        return normalize_money(question, value)
    if kind == "file":
        from .file_values import normalize_files
        return normalize_files(question, value)
    if kind == "itinerary":
        from .itinerary_values import normalize_itinerary
        return normalize_itinerary(question, value)
    from .types_extra import EXTRA_TYPES, check_pattern, normalize_extra_answer
    if kind in EXTRA_TYPES and kind != "dropdown":
        return normalize_extra_answer(question, value)
    if kind in {"short_text", "long_text", "email", "phone", "url"}:
        maximum = {"short_text": 500, "long_text": 5000, "email": 254, "phone": 32, "url": 2048}[kind]
        value = text(value, min(maximum, bounds.get("max_length", maximum)))
        if len(value) < bounds.get("min_length", 0):
            raise ProfileValueError(ngettext(
                "Use at least %(count)s character.", "Use at least %(count)s characters.",
                bounds["min_length"]) % {"count": bounds["min_length"]})
        check_pattern(question, value)
        if kind == "email":
            try:
                validate_email(value)
            except ValidationError:
                raise ProfileValueError(gettext("Enter a valid email address, like name@example.com.")) from None
        if kind == "phone":
            value = normalize_phone(value)
        if kind == "url":
            value = https_url(value)
        return value
    if kind == "number":
        try:
            value = _canonical_number(value)
        except ValueError:
            raise ProfileValueError(gettext("Enter a number.")) from None
        if ("min" in bounds and value < bounds["min"]) or ("max" in bounds and value > bounds["max"]):
            raise ProfileValueError(_range_refusal(bounds.get("min"), bounds.get("max")))
        return value
    if kind in {"date", "date_of_birth"}:
        if kind == "date_of_birth":
            return normalize_dob(value)
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ProfileValueError(gettext("Use a date like 2026-12-31."))
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ProfileValueError(gettext("Enter a valid calendar date.")) from None
    if kind == "yes_no":
        if type(value) is not bool:
            raise ProfileValueError(gettext("Answer yes or no."))
        return value
    if kind in {"single_choice", "multi_choice", "dropdown"}:
        return choice_answer(question, value)
    if kind == "emergency_contact":
        return emergency_contact(value)
    if kind == "asset_reference":
        return normalize_profile_value("resume", value)
    raise ProfileValueError("Derived values must use derivations.")
