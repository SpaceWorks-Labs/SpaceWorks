"""Who decides after a one-space restore: the live record or the backup, for what people chose about themselves.

Decision 2348: a restore never brings back something a person removed or withdrew after the backup. ``LIVE_DECIDES``
says per type what counts as that; ``space_restore_withdrawals`` applies it. A live value that is *less* strict than
the backup is not kept: the backup's stricter one returns, and the person is asked again. ``BACKUP_DECIDES`` holds the
columns that look like a person's choice and are not, with the reason. A test asks for a decision on every yes/no and
"ended at" column of a type about a person, whatever its name, and on every consent-like name elsewhere
(``tests/test_space_restore_choices_unit.py``).
"""

import re
from typing import NamedTuple


class Kept(NamedTuple):
    off: tuple = ()        # shown or allowed while true: false now stays false
    hide: tuple = ()       # hidden while true: true now stays true
    gone: tuple = ()       # (lead, *with it): emptied now stays empty
    ended: tuple = ()      # (lead, *with it): a date set now, empty in the backup, stays set
    replaced: tuple = ()   # (lead, *with it): the person's present one instead of the backup's, or none
    narrowed: tuple = ()   # lists: only what is still in the live list
    refused: tuple = ()    # {purpose: {"accepted": ...}}: a purpose no longer accepted
    states: tuple = ()     # (column, states, *with it): a state reached since stays
    closes: tuple = ()     # (column, states, *flags): these states switch the flags off
    also: tuple = ()       # copied with any of the above, so that dates and versions stay true
    whole: tuple = ()      # the present choice decides, wider or narrower
    # Live rows the backup does not have: "all", or (column, values). ``key`` finds the same choice under another id.
    since: tuple = ()
    key: tuple = ()
    person: str = ""       # only rows with this column set are somebody's; the others follow the backup
    released: bool = False  # a row that is gone now stays gone


_PHOTO = ("photo_object_key", "photo_content_type", "photo_size_bytes", "photo_consent_at", "photo_consent_version")
_VERIFY = {"off": ("verify_show_name", "verify_show_photo")}
ALL = ("all",)
RETIRED = ("aborted", "deleting", "expiring", "expired")
ERASURE = "makerspaces.MembershipErasureRequest"
PRESENTATION = "events.EventMemberPresentation"
RESUME, RESUME_WORK = "events.HackathonParticipantAsset", "events.SubmissionAssetWork"
GALLERY, GALLERY_ITEM = "events.GalleryConsent", "events.GalleryConsentItem"

LIVE_DECIDES = {
    # Cards: the face photo, and what a scan shows about the holder.
    "makerspaces.MemberCard": Kept(
        **_VERIFY, also=("verify_consent_at", "verify_consent_version"),
        replaced=((*_PHOTO, "photo_consent_locale", "photo_review_state", "photo_review_note", "photo_reviewed_at",
                   "photo_reprint_needed", "photo_reprint_marked_at"),)),
    "events.EventIdCard": Kept(**_VERIFY, also=("verify_consent_at",), replaced=(_PHOTO,)),
    "id_programmes.IdProgrammeCard": Kept(
        **_VERIFY, also=("verify_consent_at",), replaced=(_PHOTO,),
        # A card erased on the person's request (``card_erase.erase_unlinked``) stays revoked and empty.
        gone=(("name", "email", "email_digest", "answers", "invite_digest", "status", "status_reason", "revoked_at"),)),
    "card_designs.CardPhotoEraserOptOut": Kept(
        since=ALL, key=("member_card", "programme_card", "event_card", "staff_card")),
    # Membership: consents, guardians, the profile and answers.
    # "Do not renew" costs money when it is undone: the term is live, so the next one would be charged.
    "makerspaces.MakerspaceMembership": Kept(ended=(("renewal_cancelled_at",),)),
    "makerspaces.MembershipConsent": Kept(ended=(("withdrawn_at",),)),
    "makerspaces.GuardianConsent": Kept(ended=(("revoked_at", "revoked_by"),)),
    "makerspaces.MinorProfile": Kept(gone=(
        ("guardian_user",), ("guardian_name",), ("guardian_email",), ("guardian_phone",))),
    "makerspaces.MemberProfile": Kept(
        off=("is_visible", "public_visible", "show_activity_graph", "show_events", "show_speaking", "show_projects",
             "show_machine_activity", "show_bookings", "show_loans", "show_attended_events", "show_certifications"),
        gone=(("headline",), ("institution",), ("bio",), ("links",), ("skills",), ("interests",), ("languages",),
              ("education",), ("domains",), ("github_username", "github_contributions", "github_synced_at")),
        also=("public_consented_at",)),
    # A person's public address belongs to the account, whichever space's profile it once pointed at.
    "makerspaces.PublicHandle": Kept(whole=("handle", "claimed_at", "changed_at"), since=ALL, key=("user",),
                                     person="user", released=True),
    "makerspaces.MemberProject": Kept(off=("public_visible",)),
    "makerspaces.MembershipSummaryOptOut": Kept(since=ALL, key=("user",)),
    ERASURE: Kept(states=(("status", ("approved", "rejected", "withdrawn"), "member_note", "decision_note",
                           "decided_by", "decided_at"),), since=("status", ("requested", "approved")),
                  ended=(("told_at", "told_by"),)),  # the message that proved it can be deleted since
    "member_answers.MemberAnswer": Kept(gone=(("value",),)),  # and ``_withdrawn_answers`` for a sealed "null"
    # Messages: a ledger of what the person said, and their own channel choices.
    "integrations.MessagingConsent": Kept(since=ALL),
    "notifications.MemberNotificationPreference": Kept(
        whole=("enabled", "daily_digest"), since=ALL, key=("user", "feature", "channel")),
    "notifications.NotificationPreference": Kept(
        whole=("channels", "email_fallback", "event_overrides", "quiet_hours"), since=ALL, key=("user", "category")),
    "maintenance.TechnicianContact": Kept(gone=(
        ("telegram_opted_in_at", "telegram_chat_id"), ("whatsapp_opted_in_at",), ("sms_opted_in_at",))),
    # Who is here now, on screens.
    "presence.PresencePreference": Kept(
        whole=("hide_on_display", "hidden_from_screens"), since=ALL, key=("account",)),
    "presence.PresenceSession": Kept(hide=("hide_on_display",)),
    # Events
    PRESENTATION: Kept(
        off=("print_photo_consent", "public_card_consent"), narrowed=("public_card_scopes",),
        gone=(("selected_profile", "selected_membership", "source_revision"),),
        also=("consent_revision", "consented_at", "revoked_at", "version")),
    "events.EventCrewMember": Kept(
        off=("show_publicly",), gone=(("dietary",),),
        closes=(("state", ("declined", "withdrawn", "removed"), "show_publicly"),)),
    "events.EventRoleAssignment": Kept(
        off=("display_on_page",),
        closes=(("state", ("declined", "withdrawn", "revoked"), "display_on_page"),)),
    "events.EventAttendanceCertificate": Kept(off=("holder_name_public",)),
    "events.HackathonFinderProfile": Kept(off=("opted_in",), gone=(("intro",), ("skills",)), also=("version",)),
    "events.HackathonApplication": Kept(refused=("optional_consents",)),
    "events.ParticipantSponsorResumeConsent": Kept(
        states=(("state", ("revoked",), "revoked_at"),), also=("consent_revision", "version")),
    RESUME: Kept(off=("public_requested",)),
    GALLERY: Kept(off=("metadata_public",), also=("metadata_generation", "version")),
    GALLERY_ITEM: Kept(off=("active",), also=("generation",)),
    "events.HackathonSubmission": Kept(off=("public_requested",), narrowed=("public_asset_ids",)),
    "events.SubmissionAsset": Kept(off=("public_requested",)),
    "events.SubmissionLink": Kept(off=("public_requested",)),
    "operations.SavedView": Kept(off=("shared",)),
}
# The written history of a consent that stays withdrawn: (history, its consent, what makes one entry).
HISTORIES = (
    ("events.SponsorResumeConsentHistory", "events.ParticipantSponsorResumeConsent", ("consent", "revision")),
    ("events.GalleryConsentRevision", GALLERY, ("consent", "revision")),
)

_SPACE = "a setting of the space or of a thing in it, made by staff; it says nothing about one person"
_CODE = "a random code or a key, not a choice"
_FACT = "a fact or a step that staff or the system record; the person chooses nothing with it"
_STAFF = "staff grant and end it; decision 2366 keeps only what the person ended"
_ASKED = "a request the person cancelled comes back as it was; decision 2366 keeps only left spaces and given-up event places"
_ENDS_WITH = "ends with the membership or the place it belongs to (space_restore_departures)"
_COPY = "written once and never changed; the live consent beside it decides what is shown"
# label -> ({column: why}); "*" for every column of a type that is not a person's
BACKUP_DECIDES = {
    **{label: {"*": _SPACE} for label in (
        "bookings.BookableSpace", "bookings.BookingResourcePageSection", "events.Event", "events.EventCardSettings",
        "events.EventPageSection", "events.EventParticipationSettings", "events.EventRolePosting", "events.EventSeries",
        "events.EventSession", "events.EventTicketType", "events.HackathonProgrammeOptions", "events.JudgingRound",
        "events.SubmissionStage", "id_programmes.IdProgramme", "integrations.NotificationPreference",
        "integrations.EmailNotificationMute", "inventory.InventoryAsset", "inventory.InventoryProduct", "machines.Machine", "machines.MachineConsumablePool",
        "machines.MachineTypeDocument", "makerspaces.CommunityPolicy", "makerspaces.DayPassProduct",
        "makerspaces.GuardianConsentTerms", "makerspaces.Makerspace", "makerspaces.MakerspaceMembershipSettings",
        "makerspaces.MemberCardSettings", "makerspaces.MembershipPlan", "presence.PresenceSettings")},
    **{label: {column: _CODE} for label, column in (
        ("devices.Device", "public_key"), ("events.EventMemberCard", "public_id"))},
    **{label: {"public_requested": _COPY} for label in ("events.SnapshotAsset", "events.SnapshotLink")},
    # Yes/no and "ended at" columns of types about a person. Each was looked up: the person decides none of them.
    "bookings.Booking": {"public_token": _CODE, "cancelled_at": _ASKED, "is_house": _FACT},
    "card_designs.CardDesignAsset": {"ready": _FACT},
    "card_designs.StaffCard": {"revoked_at": _ENDS_WITH},
    "event_reimbursements.ReimbursementClaim": {"appeal_used": _FACT},
    "events.AdmissionStageReviewer": {"removed_at": _STAFF},
    "events.ApplicationDecision": {"active_draft": _FACT},
    "events.EventConsumablePlanContext": {"active": _FACT},
    "events.EventFeedbackResponse": {"certificate_requested": "asked once, with the feedback; nobody can take it back"},
    "events.EventHelpRequest": {"cancelled_at": _ASKED},
    "events.EventLoanContext": {"active": _FACT},
    "events.EventRegistration": {
        "cancelled_at": "space_restore_departures keeps a place given up by its holder", "date_review_required": _FACT,
        "is_crew": _FACT},
    "events.EventShift": {"waitlist_enabled": _SPACE, "approval_required": _SPACE},
    "events.EventVenueFee": {"charge_retry_blocked": _FACT},
    "events.EventFeedbackSurvey": {"anonymous": _SPACE},
    "events.MentorRound": {"allow_fresh_eyes_override": _SPACE, "allow_conflict_override": _SPACE},
    "events.HackathonTeamMember": {"left_at": "the team's roster; the person leaves it again on the team page"},
    "events.JudgeConflict": {"active": "part of the judging, which goes back as a whole: assignments, scores, conflicts"},
    "events.MentorConflict": {"active": "part of the mentoring round, which goes back as a whole"},
    "events.MentorRoundCheckin": {"away": "a mentor's answer for one round, about work and not about themselves"},
    "events.MentorTeamAssignment": {"ended_at": _STAFF},
    "events.OfficeHoursBooking": {"cancelled_at": _ASKED},
    "events.StageFormAssignment": {"imported_paused": _FACT, "cancelled_at": _STAFF},
    "events.SubmissionSnapshot": {"late": _FACT},
    "hardware_requests.HardwareRequest": {
        "public_token": _CODE, "requester_contact_verified": _FACT, "anonymous_idempotency_key_fingerprint": _CODE,
        "anonymous_payload_fingerprint": _CODE},
    "inventory.EquipmentProposalReceipt": {"imported_nonreplayable": _FACT},
    "machines.CertificationGrant": {"revoked_at": _STAFF},
    "machines.GuestCertificationGrant": {"revoked_at": _STAFF},
    "machines.MachineAccessGrant": {"revoked_at": _STAFF},
    "machines.MachineServiceRequest": {
        "public_token": _CODE, "cancelled_at": _ASKED, "urgent": "part of the job as it was asked for",
        "own_material": "part of the job as it was asked for", "prepay": _FACT, "imported_head_notified": _FACT},
    "machines.MachineSession": {"ended_at": _FACT, "flagged": _FACT, "billable": _FACT},
    "machines.SupervisedParticipant": {"removed_at": _STAFF},
    "machines.SupervisedUse": {"ended_at": _FACT},
    "maintenance.WorkOrder": {"takes_machine_down": _FACT},
    "makerspaces.GuestPass": {"revoked_at": _ENDS_WITH},
    "makerspaces.MembershipRequest": {
        "auto_activate_on_claim": _FACT, "via_invite": _FACT, "admission_managed": _FACT, "rejoining": _FACT},
    "makerspaces.MembershipTitleAssignment": {"is_primary": _STAFF},
    "makerspaces.ModuleSettingsGrant": {"revoked_at": _STAFF},
    "payments.PriceDiscount": {"is_active": _STAFF},
    "events.EventAward": {"public_requested": "whether the judges announce the award, not the winner's choice"},
    "events.EventStageMilestone": {"withdrawn_at": "staff take a milestone back; it is not a consent"},
    "events.GalleryEntry": {"*": "a published page of the gallery; it shows only what the live consent still allows"},
    "events.GalleryEntryAsset": {"*": "part of a published gallery page; the live consent decides what it shows"},
    "events.GalleryEntryLink": {"*": "part of a published gallery page; the live consent decides what it shows"},
    "events.HackathonTeam": {
        "public_id": _CODE, "public_profile_refs": "no code writes it", "eligibility_issue": _FACT, "deleted_at": _STAFF,
        "seeking_members": "the team looks for more people; the finder shows a person only by their own opted_in"},
    "makerspaces.ShowcaseHide": {"*": "staff hide a skill or project from the showcase; the person did not ask for it"},
}
_PERMISSION_OF = "the superadmin who may name roles for it; the posting is the event's, not theirs"
# A type decided as a whole ("*") that also points at a person: why it still says nothing about them.
NOT_ABOUT_THEM = {
    "events.EventRolePosting": _PERMISSION_OF,
    "makerspaces.Makerspace": "the space's own anonymous account, which is nobody",
    "makerspaces.ShowcaseHide": "BACKUP_DECIDES says why: staff hide it, not the person",
}
# Columns of a type in ``LIVE_DECIDES`` that nobody withdraws.
NOT_A_CHOICE = {
    "makerspaces.MakerspaceMembership": {
        "receives_notifications": "staff choose who gets the space's staff messages", "can_refer": _STAFF,
        "can_verify": _STAFF, "revoked_at": "space_restore_departures keeps the end of somebody who left"},
    "makerspaces.MemberCard": {"revoked_at": _ENDS_WITH},
    "makerspaces.MinorProfile": {"declared_under_age": "staff record it; what the guardian can withdraw is decided above"},
    "events.EventIdCard": {"role_locked": _FACT, "revoked_at": _ENDS_WITH},
    "events.HackathonApplication": {"date_review_required": _FACT},
    "presence.PresenceSession": {"ended_at": "a visit is over at its expiry in any case"},
    "events.EventAttendanceCertificate": {"public_verification_enabled": _SPACE, "revoked_at": _STAFF},
    "events.EventCrewMember": {"staff_hidden": "staff hide a crew entry; the person's own switch is show_publicly"},
    RESUME: {"public_id": _CODE, "deleted_at": "_deleted_resumes keeps a deleted résumé deleted"},
    "events.SubmissionAsset": {"public_id": _CODE, "deleted_at": "a file of the team's project, not of one person"},
    "events.ParticipantSponsorResumeConsent": {"consented_at": "the date of the consent the backup holds"},
    "integrations.MessagingConsent": {"lifted_suppression_id": "part of a ledger row; every live row is kept"},
    "card_designs.CardPhotoEraserOptOut": {"opted_out_at": "the row itself is the choice, and it is kept"},
    "makerspaces.MemberProfile": {"avatar_key": "space_restore_pictures follows the account's picture"},
    "maintenance.TechnicianContact": {
        "channels": "staff choose how to call; a channel without consent is not used",
        "is_archived": _STAFF, "opt_in_digest": "an unused invitation; the person still has to agree", "opt_in_expires_at": "as opt_in_digest"},
    "events.EventRoleAssignment": {
        "consent_revision": "which consent text was shown when the role was taken", "date_review_required": _FACT,
        "imported_inert": _FACT},
}
# Who a type is about: any account it names, unless the column only says which staff member did something, and any
# record of one person. A new link under another name counts as a person until somebody adds it here.
STAFF_STAMP = re.compile(
    r"^(accepted|activated|added|approved|archived|assigned|cancelled|claimed|closed|collected|created|decided|ended|"
    r"extended|granted|handled|invited|issued|published|reassigned|recorded|removed|requested|reviewed|revoked|started|"
    r"stopped|updated|verified|witnessed)_by$|^(actor|creator)$")
RECORDS_OF_A_PERSON = frozenset({
    "makerspaces.MakerspaceMembership", "makerspaces.MembershipRequest", "makerspaces.MemberProfile", "makerspaces.MemberCard",
    "events.EventRegistration", "events.HackathonApplication", "events.EventRoleAssignment"})
ENDED_AT = re.compile(r"(^|_)(cancell?ed|revoked|declined|withdrawn|removed|left|ended|deleted|erased|unsubscribed|opted_out)_at$")
LOOKS_LIKE_A_CHOICE = re.compile(
    r"consent|opt_out|opted|opt_in|subscri|withdrawn|(^|_)public(_|$)|publicly|allow_|share_with|anonym|visib|(^|_)show_|hide|hidden|(^|_)display_on|"
    r"marketing|shared$|mute|suppress|^photo_|avatar|erased|email_fallback|^channels$")
TYPE_OF_CHOICE = re.compile(r"OptOut|Consent|Preference|Suppression|Block$|Mute|Erasure|Hide$")


def columns_of(rule):
    """Every column a rule names."""
    names = [*rule.off, *rule.hide, *rule.narrowed, *rule.refused, *rule.also, *rule.whole, *rule.key]
    if rule.person:
        names.append(rule.person)
    for group in (*rule.gone, *rule.ended, *rule.replaced):
        names += group
    for column, _states, *rest in (*rule.states, *rule.closes):
        names += (column, *rest)
    if rule.since and rule.since != ALL:
        names.append(rule.since[0])
    return set(names)
