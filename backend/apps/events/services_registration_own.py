"""The member corrects the answers of their own registration (api-contract-r2 F3)."""
from django.utils import timezone
from django.utils.translation import gettext

from apps.forms_schema.questions import form_questions

from .hackathons.admission_bridge import require_ordinary_transition
from .models import Event, EventRegistration
from .programme.commands import ProgrammeConflict
from .services_registration_preparation import ordinary_form
from .services_registration_receipts import registration_receipt
from .services_registration_tools import RESTORABLE, _lock, save_answers_locked
from .services_write_boundary import event_write


def closed_by_approval(registration):
    """Staff decided on these answers, so from then on only staff correct them."""
    return bool(registration.event.registration_requires_approval and registration.status in RESTORABLE
                and registration.status != EventRegistration.Status.PENDING_APPROVAL)


def may_edit_answers(registration, *, now=None):
    """While the place is held or waited for and the event has not begun; never after an approval (decision 2331)."""
    event = registration.event
    if closed_by_approval(registration):
        return False
    return bool(form_questions(event.custom_form) and event.status == Event.Status.PUBLISHED
                and registration.status in RESTORABLE and (now or timezone.now()) < event.starts_at)


@ordinary_form
@event_write
@registration_receipt
def edit_own_registration_answers(registration, *, actor, custom_answers=None, form_payload=None, operation_id=None):
    event, locked = _lock(registration, actor, own=True)
    require_ordinary_transition(locked)
    locked.event = event
    if not may_edit_answers(locked):
        raise ProgrammeConflict("answers_closed", gettext("These answers can no longer be changed. Contact the organisers."))
    return save_answers_locked(event, locked, actor=actor, custom_answers=custom_answers)
