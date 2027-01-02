"""Decision 223 (k), lane L3b: minors, guardian consent, volunteer hours and credit, organization bookings.

Ids, versions, counts, amounts and field names only: never a birth date, a guardian contact detail, a typed
signature, the consent text, a volunteer description or a staff-written note.
"""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("makerspace.community_policy_updated", gettext_noop("Community policy changed"), ("fields",)),
    P("membership.minor_recorded", gettext_noop("Minor recorded")),  # metadata is denied: the emitter spreads a conditional key into meta
    P("membership.minor_cleared", gettext_noop("Minor record cleared")),
    P("membership.minor_guardian_removed", gettext_noop("Minor's guardian removed"), ("consents_revoked",)),
    P("membership.minor_guardian_corrected", gettext_noop("Minor's guardian corrected"), ("changed", "kinds_before", "kinds_after")),
    P("membership.minor_guardian_linked", gettext_noop("Guardian connected their account")),
    P("membership.minor_guardian_link_sent", gettext_noop("Guardian link sent")),
    P("membership.minor_guardian_link_resent", gettext_noop("Guardian link sent again")),
    P("membership.minor_guardian_asked_again", gettext_noop("Guardian asked to sign again")),
    P("membership.minor_guardian_disconnected", gettext_noop("Guardian's account disconnected"), ("reason_code", "consents_revoked", "own_address")),
    P("membership.guardian_terms_published", gettext_noop("Guardian consent text published"), ("version",)),
    P("membership.guardian_consent_signed", gettext_noop("Guardian consent signed"), ("terms_version", "method")),
    P("membership.guardian_consent_revoked", gettext_noop("Guardian consent revoked")),
    P("membership.volunteer_hours_logged", gettext_noop("Volunteer hours logged")),
    P("membership.volunteer_hours_decided", gettext_noop("Volunteer hours decided"), ("approved", "minutes")),
    P("membership.volunteer_hours_imported", gettext_noop("Event shift hours imported"), ("count",)),
    P("membership.volunteer_hours_corrected", gettext_noop("Imported volunteer hours corrected"),
      ("previous_minutes", "corrected_minutes")),
    P("membership.volunteer_hours_correction_needed", gettext_noop("Reviewed volunteer credit needs correction"),
      ("previous_minutes", "corrected_minutes")),
    P("membership.volunteer_credit_created", gettext_noop("Volunteer credit earned"), ("minutes", "kind")),
    P("membership.volunteer_credit_applied", gettext_noop("Volunteer credit applied to a charge"),
      ("payment_id", "applied_amount")),
    P("membership.volunteer_credit_voided", gettext_noop("Volunteer credit voided")),
    P("membership.volunteer_credit_renewal_linked", gettext_noop("Volunteer credit linked to a renewal"),
      ("currency",)),
    P("membership.volunteer_credit_restored", gettext_noop("Volunteer credit restored"), ("amount", "currency")),
    P("membership.covered_renewal_cancelled", gettext_noop("Credit-covered renewal cancelled")),
    P("membership.renewal_credit_review_opened", gettext_noop("Renewal cancellation needs credit review")),
    P("membership.renewal_credit_review_resolved", gettext_noop("Renewal cancellation credit review resolved"),
      ("credits_restored", "currency")),
    P("booking.organization_linked", gettext_noop("Booking made for an organization")),
)
