"""Editable operational wording. Mandatory security wording never enters this registry."""
from django.utils.translation import gettext_noop

EVENTS = ("staff_role_granted", "staff_role_changed", "staff_role_revoked", "access_restricted", "access_restored", "authority_changed")

LABELS = {
    "staff_role_granted": gettext_noop("Staff role granted or restored"),
    "staff_role_changed": gettext_noop("Staff role or machine scope changed"),
    "staff_role_revoked": gettext_noop("Staff role revoked summary"),
    "access_restricted": gettext_noop("Account restriction summary"),
    "access_restored": gettext_noop("Account restoration summary"),
    "authority_changed": gettext_noop("Organization authority summary"),
}


def template_entries():
    from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag
    return {("accounts", audience, event): EmailTemplateRegistryEntry(
        label=LABELS[event],
        description=gettext_noop("Optional operational notice. Required security confirmations use fixed platform wording."),
        fields=[{"name": "makerspace.name", "description": gettext_noop("Makerspace name.")}],
        default_subject=gettext_noop("Staff authority update"),
        default_text=gettext_noop("Sign in to review the current staff authority and change history."),
        default_html="", sample_context={"makerspace": bag(name="Demo workshop")})
        for event in EVENTS for audience in ("staff", "requester")}


def render(envelope):
    from .email_templates import render as render_template
    from .email_templates_registry_helpers import bag
    message = render_template(envelope.makerspace, "accounts",
        "staff" if envelope.audience == "staff" else "requester", envelope.event,
        {"makerspace": bag(name=envelope.makerspace.name)}, recipient=envelope.recipient)
    return {"subject": message["subject"], "text": message["text_body"], "html": message["html_body"],
            "link": f"/m/{envelope.makerspace.slug}/admin/staff" if envelope.audience == "staff"
                    else f"/m/{envelope.makerspace.slug}/admin"}
