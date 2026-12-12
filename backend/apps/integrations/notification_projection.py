"""Scalar template variables shared by the workflow envelope adapters.

The reviewed messaging catalogue is the allow-list. Email contexts may contain
contacts, notes and bearer links; none of those are copied into envelope JSON.
"""
from apps.integrations.messaging.projections import PROJECTION_KEYS, project_context


def addressed_context(space, feature, event, audience, template_context=None):
    audience = "member" if audience == "requester" else audience
    if (feature, event, audience) not in PROJECTION_KEYS:
        return {}
    values = {**(template_context or {}), "makerspace": {"name": space.name}}
    return project_context(feature, event, audience, values)


def whatsapp_template_context(envelope):
    audience = "member" if envelope.audience == "requester" else envelope.audience
    allowed = PROJECTION_KEYS.get((envelope.feature, envelope.event, audience))
    if envelope.source_kind == "payments.document" and envelope.event == "document_issued":
        allowed = ("makerspace.name", "document_kind", "document_number")
    if allowed is None:
        return None
    return {key: envelope.context[key] for key in allowed if key in envelope.context
            and type(envelope.context[key]) in (str, int, float, bool)}


def whatsapp_text(envelope):
    from .messaging.projections import render_sms
    context = whatsapp_template_context(envelope)
    if context is None:
        return None
    # Mentor-help has its separately reviewed addressed wording.
    from .notification_catalog_events_programme import MENTOR_HELP_PERSONAL_EVENT
    if envelope.event == MENTOR_HELP_PERSONAL_EVENT:
        from django.utils.translation import gettext
        return gettext("Open Mentor Desk to review the current help queue.")
    allowed = PROJECTION_KEYS.get((envelope.feature, envelope.event,
        "member" if envelope.audience == "requester" else envelope.audience), ())
    context = {key: value for key, value in context.items() if key in allowed}
    return render_sms(envelope.feature, envelope.event,
        "member" if envelope.audience == "requester" else envelope.audience, context)


def whatsapp_binding_allowed(event, audience, names, feature=""):
    """Legacy feature-less rows get the intersection, never a larger disclosure."""
    special = {
        "notification_opt_in": {"code"}, "notification_test": set(),
        "document_issued": {"makerspace.name", "document_kind", "document_number"},
        "document_issued.document": {"makerspace.name", "document_kind", "document_number",
                                     "__document_header__", "__document_media__"},
    }
    if event in special:
        return (not event.startswith("document_issued") or not feature or feature == "payments") and not set(names) - special[event]
    audience = "member" if audience == "requester" else audience
    choices = [set(keys) for (family, key, target), keys in PROJECTION_KEYS.items()
               if key == event and target == audience and (not feature or family == feature)]
    return bool(choices) and not set(names) - set.intersection(*choices)
