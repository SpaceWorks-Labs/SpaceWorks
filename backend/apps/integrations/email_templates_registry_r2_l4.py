"""Release-2 L4 membership templates: the per-space erasure decision (X29) and the
data export staff prepared (decision 2125).

Only the member who asked is notified; staff see the decision in the console. The staff
twin exists because every catalogue event carries both audiences in the editor.
"""
from django.utils.translation import gettext_noop

from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag

TEXT = {
    "erasure_approved": gettext_noop("{{ makerspace.name }} approved your request to erase your membership data. "
                        "Payment records and the audit log are kept, as the law requires."),
    "erasure_rejected": gettext_noop("{{ makerspace.name }} could not erase your membership data. "
                        "{% if decision.note %}Their note: {{ decision.note }}{% endif %}"),
    "erasure_recorded": gettext_noop("{{ makerspace.name }} recorded your request to erase your data here. "
                        "If you did not ask for this, withdraw it under Your data in your account."),
    "data_export_ready": gettext_noop("{{ makerspace.name }} prepared a copy of your data for you. "
                         "Open Your data in your account to download it before it expires. "
                         "If you did not ask for this, tell the space."),
}


def build_entries():
    entries = {}
    for event, text in TEXT.items():
        for audience in ("staff", "requester"):
            entries[("membership", audience, event)] = EmailTemplateRegistryEntry(
                label=event.replace("_", " ").capitalize(),
                description=f"{audience.capitalize()} notice for membership: {event}.",
                fields=[{"name": name, "description": "Bounded event snapshot."}
                        for name in ("makerspace.name", "event_name", "event_label", "subject.id", "subject.status", "decision.note")],
                default_subject=f"Membership: {event.replace('_', ' ')}",
                default_text=text if audience == "requester"
                else gettext_noop("Membership #{{ subject.id }}: {{ event_label }}.") if event == "data_export_ready"
                else gettext_noop("Erasure request #{{ subject.id }}: {{ event_label }}."),
                default_html="",
                sample_context={"makerspace": bag(name="Demo workshop"), "event_name": event,
                                "subject": bag(id=12, status="approved"), "decision": bag(note="")},
            )
    return entries
