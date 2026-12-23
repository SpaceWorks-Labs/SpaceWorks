"""Labels for literal audit actions that had no catalogue entry (line-platform-01-r2, R4).

Labels only: these emitters carry finance, participant or account detail, so no metadata path is
permitted until someone reviews it into the catalogue (decision 2059: constant leaves only).
"""
from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("backup.space_restore_objects_retried", gettext_noop("Space restore object copy retried")),
    P("event.reimbursement.appeal_expired", gettext_noop("Event reimbursement appeal expired")),
    P("event.reimbursement.attendance_attested", gettext_noop("Event reimbursement attendance attested")),
    P("event.reimbursement.award_accepted", gettext_noop("Event reimbursement award accepted")),
    P("event.reimbursement.claim_appealed", gettext_noop("Event reimbursement claim appealed")),
    P("event.reimbursement.claim_decided", gettext_noop("Event reimbursement claim decided")),
    P("event.reimbursement.claim_decision_corrected", gettext_noop("Event reimbursement claim decision corrected")),
    P("event.reimbursement.claim_draft_saved", gettext_noop("Event reimbursement claim draft saved")),
    P("event.reimbursement.claim_expired", gettext_noop("Event reimbursement claim expired")),
    P("event.reimbursement.claim_extended", gettext_noop("Event reimbursement claim extended")),
    P("event.reimbursement.claim_finalized", gettext_noop("Event reimbursement claim finalized")),
    P("event.reimbursement.claim_opened", gettext_noop("Event reimbursement claim opened")),
    P("event.reimbursement.claim_screened", gettext_noop("Event reimbursement claim screened")),
    P("event.reimbursement.claim_submitted", gettext_noop("Event reimbursement claim submitted")),
    P("event.reimbursement.claim_withdrawn", gettext_noop("Event reimbursement claim withdrawn")),
    P("event.reimbursement.crew_pool_created", gettext_noop("Event reimbursement crew pool created")),
    P("event.reimbursement.direct_booking_cancelled", gettext_noop("Event reimbursement direct booking cancelled")),
    P("event.reimbursement.direct_booking_recorded", gettext_noop("Event reimbursement direct booking recorded")),
    P("event.reimbursement.forfeited", gettext_noop("Event reimbursement forfeited")),
    P("event.reimbursement.programme_configured", gettext_noop("Event reimbursement programme configured")),
    P("event.reimbursement.programme_initialized", gettext_noop("Event reimbursement programme initialized")),
    P("event.reimbursement.receipt_override", gettext_noop("Event reimbursement receipt override")),
    P("event.reimbursement.request_decided", gettext_noop("Event reimbursement request decided")),
    P("event.reimbursement.request_draft_created", gettext_noop("Event reimbursement request draft created")),
    P("event.reimbursement.request_expired", gettext_noop("Event reimbursement request expired")),
    P("event.reimbursement.request_withdrawn", gettext_noop("Event reimbursement request withdrawn")),
    P("event.reimbursement.waitlist_preview_available", gettext_noop("Event reimbursement waitlist preview available")),
    P("event.stage_file.initiated", gettext_noop("Event stage file initiated")),
    P("event.stage_file.uploaded", gettext_noop("Event stage file uploaded")),
    P("event.stage_form.activation_requested", gettext_noop("Event stage form activation requested")),
    P("event.stage_form.configured", gettext_noop("Event stage form configured")),
    P("event.stage_form.draft_created", gettext_noop("Event stage form draft created")),
    P("event.stage_form.published", gettext_noop("Event stage form published")),
    P("event.stage_form.retired", gettext_noop("Event stage form retired")),
    P("event.stage_form.shortlist_command", gettext_noop("Event stage form shortlist command")),
    P("event.stage_form.shortlist_published", gettext_noop("Event stage form shortlist published")),
    P("event.stage_form.shortlist_withdrawn", gettext_noop("Event stage form shortlist withdrawn")),
    P("showcase.account_created", gettext_noop("Showcase demo account created")),
)
