"""The reminder kinds a makerspace can word and route (FEAT-MESSAGING, decision 960 item 6).

Every kind rides an EXISTING catalogue event, so the member's preference matrix, the tenant
matrix and the census of catalogue events are untouched: a kind only decides which wording
applies and which source revalidates the send.

* `renewal_due` / `grace_started` / `lapsed` -- the existing renewal reminder steps
  (`membership_renewal_reminders`: `day:N` steps map to `renewal_due`, which covers "due" and
  "today"). Those envelopes carry `reminder_id`, resolved back to a kind below.
* `grace_ending`, `payment_pending`, `application_waiting` -- new nudges owned by
  `reminder_nudges`; each has its own source kind.
"""
from dataclasses import dataclass

from django.utils.translation import gettext_noop

TERM_SOURCE = "membership.term"
GRACE_ENDING_SOURCE = "reminder.grace_ending"
PAYMENT_SOURCE = "reminder.payment_pending"
APPLICATION_SOURCE = "reminder.application_waiting"
NUDGE_SOURCES = {GRACE_ENDING_SOURCE: "grace_ending", PAYMENT_SOURCE: "payment_pending",
                 APPLICATION_SOURCE: "application_waiting"}
# Single-message routing applies to every reminder envelope below.
ROUTED_EVENT_SOURCES = (TERM_SOURCE, *NUDGE_SOURCES)

PLACEHOLDERS = ("first_name", "space_name", "plan", "due_date", "amount", "link")


@dataclass(frozen=True)
class ReminderKind:
    key: str
    label: str
    event: str          # the catalogue event the envelope carries
    is_new: bool        # new kinds have their own default copy; legacy kinds keep the legacy default
    subject: str
    body: str
    short: str


KINDS = (
    ReminderKind("renewal_due", gettext_noop("Renewal due"), "renewal_due", False,
        gettext_noop("Your {space_name} membership renews on {due_date}"),
        gettext_noop("Hi {first_name},\n\nYour {plan} membership at {space_name} is due on {due_date}. Manage it here: {link}"),
        gettext_noop("{space_name}: your membership is due on {due_date}. {link}")),
    ReminderKind("grace_started", gettext_noop("Grace period started"), "grace_started", False,
        gettext_noop("Your {space_name} membership has entered its grace period"),
        gettext_noop("Hi {first_name},\n\nYour {plan} membership at {space_name} ended, but you can still renew until {due_date}. Renew here: {link}"),
        gettext_noop("{space_name}: renew your membership by {due_date}. {link}")),
    ReminderKind("grace_ending", gettext_noop("Grace period ending"), "grace_started", True,
        gettext_noop("Last chance to renew your {space_name} membership"),
        gettext_noop("Hi {first_name},\n\nThe grace period for your {plan} membership at {space_name} ends on {due_date}. Renew here: {link}"),
        gettext_noop("{space_name}: your grace period ends on {due_date}. Renew: {link}")),
    ReminderKind("lapsed", gettext_noop("Membership lapsed"), "lapsed", False,
        gettext_noop("Your {space_name} membership has lapsed"),
        gettext_noop("Hi {first_name},\n\nYour {plan} membership at {space_name} has lapsed. You can rejoin here: {link}"),
        gettext_noop("{space_name}: your membership has lapsed. {link}")),
    ReminderKind("payment_pending", gettext_noop("Payment pending"), "payment_due", True,
        gettext_noop("Your {space_name} payment is still pending"),
        gettext_noop("Hi {first_name},\n\nYour payment of {amount} to {space_name} has not been completed yet. Finish it here: {link}"),
        gettext_noop("{space_name}: your payment of {amount} is still pending. {link}")),
    ReminderKind("application_waiting", gettext_noop("Application waiting"), "request_pending", True,
        gettext_noop("Your {space_name} application is still being reviewed"),
        gettext_noop("Hi {first_name},\n\nYour application to {space_name} is still waiting for staff review. You can check it here: {link}"),
        gettext_noop("{space_name}: your application is still waiting for review. {link}")),
)
KIND_KEYS = tuple(kind.key for kind in KINDS)
BY_KEY = {kind.key: kind for kind in KINDS}

# What each kind's placeholders look like in the live preview.
SAMPLE_VALUES = {"first_name": "Alex", "space_name": "Demo Makerspace", "plan": "Standard",
                 "due_date": "2026-12-01", "amount": "25.00 USD", "link": "https://example.org/member"}


def term_kind(reminder_kind):
    """The wording kind for a renewal ReminderSchedule step name."""
    if reminder_kind in ("grace_started", "lapsed"):
        return reminder_kind
    return "renewal_due" if str(reminder_kind).startswith("day:") else None


def kind_for(envelope):
    """The reminder kind an envelope belongs to, or None when it is not a reminder."""
    if envelope.source_kind in NUDGE_SOURCES:
        return NUDGE_SOURCES[envelope.source_kind]
    if envelope.source_kind != TERM_SOURCE:
        return None
    reminder_id = (envelope.context or {}).get("reminder_id")
    if not reminder_id:
        return None
    from apps.operations.models_reminders import ReminderSchedule
    step = ReminderSchedule.objects.filter(pk=reminder_id, makerspace_id=envelope.makerspace_id).values_list(
        "kind", flat=True).first()
    return term_kind(step)
