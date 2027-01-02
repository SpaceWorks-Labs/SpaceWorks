"""Qualified programme descriptors keep historical wire keys and private audiences."""
from django.utils.translation import gettext_noop

ROLE_EVENTS = ("role.submit", "role.approve", "role.reject", "role.decline", "role.withdraw",
    "role.revoke", "role.complete", "role.reopen_answers", "role.reconfirm", "role.event_cancelled")
SUBMISSION_EVENTS = ("submit", "amend", "withdraw", "lock")
JUDGING_EVENTS = ("judge_assigned", "assignment_invalidated", "results_published", "stage_shortlisted",
    "stage_not_shortlisted", "stage_deadline_reminder", "stage_promoted", "judge_reminder", "finalists_announced", "peoples_choice_open")
STAGE_EVENTS = tuple("stage_form." + key for key in ("opened", "overdue", "cancelled", "reassigned",
    "extended", "reopened", "rescheduled", "reminder", "incomplete_warning", "shortlisted"))
GALLERY_EVENTS = ("gallery_published", "gallery_withdrawn")
PROGRAMME_UPDATES = ROLE_EVENTS + SUBMISSION_EVENTS + JUDGING_EVENTS + STAGE_EVENTS + GALLERY_EVENTS + (
    "contribution_update", "answer_date_review", "rsvp_reminder")
LABELS = {
    "role.submit": gettext_noop("Contributor application submitted"),
    "role.approve": gettext_noop("Contributor application approved"),
    "role.reject": gettext_noop("Contributor application reviewed"),
    "role.decline": gettext_noop("Contributor invitation declined"),
    "role.withdraw": gettext_noop("Contributor application withdrawn"),
    "role.revoke": gettext_noop("Contributor assignment revoked"),
    "role.complete": gettext_noop("Contribution completed"),
    "role.reopen_answers": gettext_noop("Contributor answers reopened"),
    "role.reconfirm": gettext_noop("Contributor reconfirmation required"),
    "role.event_cancelled": gettext_noop("Contributor event cancelled"),
    "submit": gettext_noop("Project submitted"), "amend": gettext_noop("Project amended"),
    "withdraw": gettext_noop("Project withdrawn"), "lock": gettext_noop("Project locked"),
    "judge_assigned": gettext_noop("Judging assignment received"),
    "assignment_invalidated": gettext_noop("Judging assignment invalidated"),
    "results_published": gettext_noop("Event results published"),
    "stage_shortlisted": gettext_noop("Project shortlisted for a stage"),
    "stage_not_shortlisted": gettext_noop("Stage shortlist decision available"),
    "stage_deadline_reminder": gettext_noop("Project stage deadline approaching"),
    "stage_promoted": gettext_noop("Project moved to the next stage"),
    "judge_reminder": gettext_noop("Judging deadline approaching"),
    "finalists_announced": gettext_noop("Published finalists available"),
    "peoples_choice_open": gettext_noop("People's choice voting opened"),
    "gallery_published": gettext_noop("Your project was published in the gallery"),
    "gallery_withdrawn": gettext_noop("Your gallery consent was withdrawn"),
    "contribution_update": gettext_noop("Event duty or mentor booking updated"),
    "answer_date_review": gettext_noop("Review answers after an event date change"),
    "rsvp_reminder": gettext_noop("Event RSVP due"),
    "stage_form.opened": gettext_noop("Stage form opened"),
    "stage_form.overdue": gettext_noop("Stage form overdue"),
    "stage_form.cancelled": gettext_noop("Stage form cancelled"),
    "stage_form.reassigned": gettext_noop("Stage form reassigned"),
    "stage_form.extended": gettext_noop("Stage form deadline extended"),
    "stage_form.reopened": gettext_noop("Stage form reopened"),
    "stage_form.rescheduled": gettext_noop("Stage form rescheduled"),
    "stage_form.reminder": gettext_noop("Stage form reminder"),
    "stage_form.incomplete_warning": gettext_noop("Stage form incomplete"),
    "stage_form.shortlisted": gettext_noop("Stage checklist milestone published"),
}
SOURCE_EVENTS = {
    "events.role_assignment": ROLE_EVENTS, "events.submission": SUBMISSION_EVENTS,
    "events.judging": JUDGING_EVENTS, "events.gallery": GALLERY_EVENTS,
    "event.stage_form": STAGE_EVENTS[:-2], "event.stage_warning": ("stage_form.incomplete_warning",),
    "event.stage_milestone": ("stage_form.shortlisted",), "events.contributor": ("contribution_update",),
    "events.answer_date": ("answer_date_review",), "events.rsvp_deadline": ("rsvp_reminder",),
}
DESCRIPTORS = tuple({"source_kind": source, "event": event, "audience": "requester" if source == "events.answer_date" else "member",
    "label": LABELS[event], "timing": "immediate", "quiet_hours": True, "digest": "category",
    "media": ("in_app",) if event in GALLERY_EVENTS else
        ("email", "in_app", "native_push", "sms", "whatsapp", "telegram", "slack", "mattermost", "discord"),
    "rooms": False, "unsupported_reason": "private_programme_notice"}
    for source, events in SOURCE_EVENTS.items() for event in events)


def descriptor(source, event):
    return next((item for item in DESCRIPTORS if item["source_kind"] == source and item["event"] == event), None)


def template_entries():
    from .email_templates_registry_helpers import EmailTemplateRegistryEntry, bag
    return {("events", "requester", event): EmailTemplateRegistryEntry(label=LABELS[event],
        description=gettext_noop("Private programme navigation. Never contains answers, scores or artifacts."),
        fields=[{"name": "makerspace.name", "description": gettext_noop("Makerspace name.")}],
        default_subject=LABELS[event], default_text=gettext_noop("An event record has an update. Sign in to review its current status and deadlines."),
        default_html="", sample_context={"makerspace": bag(name="Demo workshop")}) for event in PROGRAMME_UPDATES}


def render(envelope):
    from .email_templates import render as render_template
    from .email_templates_registry_helpers import bag
    from .notification_links import local_link
    message = render_template(envelope.makerspace, "events", "requester", envelope.event,
        {"makerspace": bag(name=envelope.makerspace.name)}, recipient=envelope.recipient)
    return {"subject": message["subject"], "text": message["text_body"], "html": message["html_body"],
        "link": local_link(envelope.makerspace, "member")}
