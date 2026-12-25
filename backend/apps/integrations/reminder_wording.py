"""Per-space reminder wording: allow-listed `{placeholders}`, never a template engine.

A tenant staff member types the copy, so it is untrusted input rendered into mail and texts:

* the only syntax is `{name}` for a name in `reminder_kinds.PLACEHOLDERS`; every other brace is
  refused at save time, so there is no attribute access, filter, loop or format spec to abuse;
* values are substituted in ONE pass over the template (a value that itself contains `{x}` is
  never re-expanded) and have control characters and newlines stripped, so a member's name
  cannot inject a header or break a text;
* a stored row that no longer validates falls back to the default copy instead of failing a send.
"""
import re

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from .reminder_kinds import BY_KEY, PLACEHOLDERS, SAMPLE_VALUES, kind_for

TOKEN = re.compile(r"\{([^{}]*)\}")
CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
LIMITS = {"email_subject": 200, "email_body": 4000, "short_text": 480}


def validate_text(text, field):
    if not isinstance(text, str):
        raise ValidationError({field: gettext("Enter text.")})
    if len(text) > LIMITS[field]:
        raise ValidationError({field: gettext("This text is too long.")})
    if field == "email_subject" and CONTROL.search(text):
        raise ValidationError({field: gettext("A subject must be a single line.")})
    unknown = sorted({name for name in TOKEN.findall(text) if name not in PLACEHOLDERS})
    stray = TOKEN.sub("", text)
    if unknown or "{" in stray or "}" in stray:
        raise ValidationError({field: gettext("Use only these placeholders, each in braces: %(names)s.")
                               % {"names": ", ".join(PLACEHOLDERS)}})
    return text


def _clean(value):
    return CONTROL.sub(" ", str(value)).strip()


def render_text(template, values):
    return TOKEN.sub(lambda match: _clean(values.get(match.group(1), "")), template)


def row_for(space_id, kind):
    from .models_reminder_routing import ReminderWording
    return ReminderWording.objects.filter(makerspace_id=space_id, kind=kind).first()


def _valid(text, field):
    try:
        validate_text(text, field)
        return bool(text.strip())
    except ValidationError:
        return False


def compose(space_id, kind, values, *, use_defaults):
    """Rendered (subject, body, short) for a kind; a field is None when unset and not defaulted."""
    spec, row = BY_KEY[kind], row_for(space_id, kind)

    def pick(field, default):
        custom = getattr(row, field, "") if row else ""
        text = custom if _valid(custom, field) else (gettext(default) if use_defaults else None)
        return render_text(text, values) if text is not None else None

    return pick("email_subject", spec.subject), pick("email_body", spec.body), pick("short_text", spec.short)


def subject_values(space, user, source_kind, event, source_id):
    """Placeholder values for one reminder, from live source rows; never from stored context."""
    from types import SimpleNamespace
    from .reminder_kinds import APPLICATION_SOURCE, PAYMENT_SOURCE
    from apps.makerspaces.website_directory import public_url
    name = (user.display_name or user.first_name or "").strip().split(" ")[0] if user else ""
    values = {"first_name": name or gettext("there"), "space_name": space.name, "plan": "", "due_date": "",
              "amount": "", "link": public_url(space, "member", "").rstrip("/")}
    from apps.makerspaces.local_time import to_local
    if source_kind == PAYMENT_SOURCE:
        from apps.payments.models import Payment
        payment = Payment.objects.filter(pk=source_id, makerspace_id=space.pk).first()
        if payment:
            values["amount"] = f"{payment.amount} {payment.currency}"
    elif source_kind == APPLICATION_SOURCE:
        pass
    else:
        from apps.makerspaces.notifications_p2_terms import MEMBERSHIP_PAGE, load
        from apps.makerspaces.membership_renewals import grace_end
        term = load(SimpleNamespace(makerspace_id=space.pk, source_id=source_id))
        if term:
            values["link"] = public_url(space, *MEMBERSHIP_PAGE)
            values["plan"] = term.plan.name
            end = grace_end(term) if event in {"grace_started", "lapsed"} else term.ends_at
            values["due_date"] = to_local(space, end).date().isoformat()
    return values


def _values(envelope):
    return subject_values(envelope.makerspace, envelope.recipient, envelope.source_kind, envelope.event,
                          envelope.source_id)


def apply_wording(envelope, channel, rendered):
    """Overlay a space's custom copy on a rendered body for one channel.

    Email gets subject and body; every other free-text channel gets the short text. WhatsApp is
    left alone here: outside the service window it sends an approved template, so custom
    wording reaches it only through the template's variable parts.
    """
    kind = kind_for(envelope)
    if kind is None or channel in {"whatsapp", "sms"}:
        return rendered
    row = row_for(envelope.makerspace_id, kind)
    spec = BY_KEY[kind]
    if row is None and not spec.is_new:
        return rendered
    subject, body, short = compose(envelope.makerspace_id, kind, _values(envelope), use_defaults=spec.is_new)
    result = dict(rendered)
    if channel == "email":
        if subject:
            result["subject"] = subject
        if body:
            result["text"], result["html"] = body, ""
    elif short:
        result["text"] = short
    return result


def sms_text(envelope):
    """The custom or new-kind default SMS text, or None to keep the reviewed legacy text."""
    kind = kind_for(envelope)
    if kind is None:
        return None
    row, spec = row_for(envelope.makerspace_id, kind), BY_KEY[kind]
    if row is None and not spec.is_new:
        return None
    return compose(envelope.makerspace_id, kind, _values(envelope), use_defaults=spec.is_new)[2]


def preview(space, kind, *, subject, body, short):
    """Rendered sample copy plus the SMS accounting the staff editor shows live."""
    from .messaging.segments import SmsBody, count_segments, prepare_sms, _encoding
    values = {**SAMPLE_VALUES, "space_name": space.name}
    out = {"subject": render_text(subject, values), "body": render_text(body, values)}
    text = render_text(short, values)
    sms = prepare_sms(text) if text else SmsBody("", 0, "gsm7")
    out.update(short_text=text, sms={"segments": count_segments(text), "encoding": _encoding(text) if text else "gsm7",
                                     "sent_text": sms.body, "truncated": sms.body != text})
    return out
