"""Bounded platform operator settings; security/authentication wording is excluded."""
from datetime import timedelta
from string import Formatter
from django.core.exceptions import ValidationError
from django.utils.translation import gettext, gettext_noop
from .notification_catalog_operations import LABELS, BODY
from .notification_catalog_governance import TEMPLATE_EVENTS

FIELDS = {"makerspace_name", "threshold", "quota_key", "period"}
DEFAULT_COOLDOWN = 21600
DEFAULT_ESCALATION = 86400


def validate(value):
    if not isinstance(value, dict) or set(value) - {"templates", "cooldown_seconds", "escalation_seconds", "space_summaries"}:
        raise ValidationError(gettext("Choose operational templates and failure alert timing only."))
    summaries = value.get("space_summaries", {})
    if not isinstance(summaries, dict) or len(summaries) > 500:
        raise ValidationError(gettext("Choose bounded per-space summary recipients."))
    for space_id, ids in summaries.items():
        if (not isinstance(space_id, str) or not space_id.isascii() or not space_id.isdecimal()
                or len(space_id) > 20 or str(int(space_id)) != space_id or int(space_id) < 1
                or not isinstance(ids, list) or len(ids) > 50
                or any(type(pk) is not int or pk < 1 for pk in ids) or len(set(ids)) != len(ids)):
            raise ValidationError(gettext("Choose bounded per-space summary recipients."))
    for key, minimum, maximum in (("cooldown_seconds", 3600, 86400), ("escalation_seconds", 86400, 604800)):
        if key in value and (type(value[key]) is not int or not minimum <= value[key] <= maximum):
            raise ValidationError(gettext("Choose a cooldown from 1 to 24 hours and escalation from 24 to 168 hours."))
    templates = value.get("templates", {})
    if not isinstance(templates, dict) or set(templates) - (set(LABELS) | TEMPLATE_EVENTS):
        raise ValidationError(gettext("Choose a supported operational notice. Security wording cannot be customised."))
    for event, fields in templates.items():
        if not isinstance(fields, dict) or set(fields) - {"subject", "body"}:
            raise ValidationError(gettext("Only the operational subject and plain-text body may be customised."))
        for key, text in fields.items():
            if not isinstance(text, str) or not text.strip() or len(text) > (200 if key == "subject" else 10000):
                raise ValidationError(gettext("Enter bounded, non-empty operational wording."))
            if any(ord(char) < 32 and char not in "\r\n\t" for char in text):
                raise ValidationError(gettext("Enter bounded, non-empty operational wording."))
            if key == "subject" and any(ord(char) < 32 or ord(char) == 127 for char in text):
                raise ValidationError(gettext("Use a single line for the subject."))
            try:
                allowed = FIELDS | {"message"} if event in TEMPLATE_EVENTS else FIELDS
                if any(field is not None and (field not in allowed or spec or conversion)
                       for _, field, spec, conversion in Formatter().parse(text)):
                    raise ValueError
            except ValueError:
                raise ValidationError(gettext("Use only the supported operational placeholders."))
    return value


def current():
    from .models_email import PlatformEmailSettings
    row = PlatformEmailSettings.objects.filter(pk=1).only("operational_notices").first()
    value = row.operational_notices if row else {}
    validate(value)
    return value


def timing():
    value = current()
    return (timedelta(seconds=value.get("cooldown_seconds", DEFAULT_COOLDOWN)),
            timedelta(seconds=value.get("escalation_seconds", DEFAULT_ESCALATION)))


def summary_recipient(space_id, user_id):
    """A platform-owned narrowing only; callers must still prove current authority.

    Mandatory security, failure and quota email never use this optional summary list.
    """
    ids = current().get("space_summaries", {}).get(str(space_id))
    return ids is None or user_id in ids


CAUSES = {
    "offer_expiry_failed": gettext_noop("Event offers past their reply deadline could not be closed. "
                                        "The server log says why."),
    "backup_busy": gettext_noop("The nightly backup did not start: another backup or restore was still running."),
    "run_not_opened": gettext_noop("The nightly backup did not start: its record could not be created. "
                                   "The server log says why."),
    "spaces_missed": gettext_noop("Some spaces had no automatic backup for a whole night. The backup schedule shows "
                                  "which, and when each was last backed up."),
    "mail_unconfirmed": gettext_noop("An email may or may not have arrived: something failed after the mail service "
                                     "had it. Ask the person; if it did not arrive, start the action again."),
}


def _about(receipt):
    """The space a platform alert is about, read now so that a renamed or deleted one is never misnamed."""
    from apps.makerspaces.models import Makerspace
    space_id = receipt.meta.get("about_space_id")
    return (Makerspace.objects.filter(pk=space_id).values_list("name", flat=True).first() or "") if space_id else ""


def render(receipt, event, *, subject=None, body=None):
    override = current().get("templates", {}).get(event, {})
    name = receipt.makerspace.name if receipt.makerspace_id else _about(receipt)
    if event == "space_backup_failed" and name and subject is None:
        subject = gettext("Backup of {makerspace_name} failed")
    cause = CAUSES.get(receipt.meta.get("cause"))
    if cause and body is None:
        body = f"{gettext(cause)} {gettext(BODY)}"
    values = {"makerspace_name": name,
        "threshold": receipt.meta.get("threshold", ""), "quota_key": receipt.meta.get("quota_key", ""),
        "period": receipt.meta.get("period", "")}
    result = {"subject": override.get("subject", subject or gettext(LABELS[event])).format(**values),
              "text": override.get("body", body or gettext(BODY)).format(**values)}
    if len(result["subject"]) > 200 or len(result["text"]) > 10000:
        raise ValidationError(gettext("Enter bounded, non-empty operational wording."))
    if any(ord(char) < 32 or ord(char) == 127 for char in result["subject"]):
        raise ValidationError(gettext("Use a single line for the subject."))
    return result


def render_governance(event, *, subject, body, makerspace_name="", threshold="", quota_key="", period=""):
    """Render once; tenant-authored braces are data, never another format template."""
    if event not in TEMPLATE_EVENTS:
        return {"subject": subject, "text": body}
    override = current().get("templates", {}).get(event, {})
    values = {"makerspace_name": makerspace_name, "threshold": threshold, "quota_key": quota_key, "period": period}
    result = {"subject": override["subject"].format(**values, message=subject) if "subject" in override else subject,
              "text": override["body"].format(**values, message=body) if "body" in override else body}
    if len(result["subject"]) > 200 or len(result["text"]) > 10000:
        raise ValidationError(gettext("Enter bounded, non-empty operational wording."))
    if any(ord(char) < 32 or ord(char) == 127 for char in result["subject"]):
        raise ValidationError(gettext("Use a single line for the subject."))
    return result
