"""What every BEFORE INSERT guard on a restorable table does with a restored row (decision 2202).

A restore inserts archived rows one by one and such a trigger cannot be deferred, so each
one is decided here: it honours the restore setting (and has a round-trip test), its
pointer is set afterwards, or it only checks facts that are the same for a new and an
archived row. ``test_space_restore_insert_guards`` fails on a guard that is not listed.
"""

HONOURS_RESTORE = frozenset({
    "devices_printer_consumption_guard",           # the job was already reported
    "events_asset_locator_reserved",               # the asset's own permanent reservation
    "events_attendance_correction_watermark_guard",  # the person was checked in again
    "events_judgepairwisecomparison_open_guard",   # the round has closed
    "events_programme_criterion_freeze",           # the round has opened
    "events_programme_rank_choice_guard",          # the round has closed
    "events_snapshot_reference_guard",             # the file has expired
})
POINTER_SET_AFTERWARDS = frozenset({
    "event_reimbursements_reimbursementclaim_rg_guard", "events_eventstageform_rg_guard",
    "events_hackathonsubmission_scope_guard", "events_stageformassignment_rg_guard",
    "events_stageformresponse_rg_guard", "events_submission_project_guard",
    "payments_eventpayoutobligation_rg_guard",
})
# Same event, team, tenant or member as its parents: true again once the parents are back.
SAME_OWNER_SUFFIXES = ("_scope_guard", "_rg_guard", "_tenant_guard", "_owner_guard")
# The tenant's PII fence must be open or owned by this operation, exactly as for any write.
PII_FENCE_SUFFIXES = ("_pii_fence_guard", "_document_fence", "_phone_fence", "_pii_fence")
FACTS_IN_THE_ROW = {
    "events_certificate_fill_event": "fills a missing event from the registration; an archived row names it",
    "presence_session_fill_account": "fills a missing account from the member; an archived row names it",
    "booking_website_integrity": "a section or picture belongs to its page's resource",
    "event_payout_parent_lock": "locks the parent obligation; refuses nothing",
    "event_search_vector_trg_fn": "computes a search column",
    "event_website_integrity": "a page, section, session or speaker belongs to its event",
    "event_website_owner_window": "session times stay inside the event's own archived times",
    "events_help_action_assignment_guard": "the named mentors belong to this event and space",
    "events_programme_application_member_guard": "the registration is the same member's",
    "events_programme_broadcast_guard": "the confirmed preview belongs to this message",
    "events_programme_certificate_subject_guard": "the certificate's person, prize and result are this event's",
    "events_programme_derivation_guard": "the date of birth is stored sealed",
    "events_programme_gallery_consent_guard": "the snapshot belongs to the team",
    "events_programme_gallery_item_guard": "the item is part of the pinned snapshot",
    "events_programme_gallery_reference_guard": "the entry shows only frozen snapshot content",
    "events_programme_presentation_guard": "the profile is the member's own",
    "events_programme_resume_consent_guard": "the consent names the exact file and member",
    "events_programme_score_guard": "scores match the round's frozen criteria",
    "events_programme_team_member_guard": "the application is the same member's",
    "events_short_link_host": "the link belongs to the event's space",
    "events_stage_selector_guard": "the form revision belongs to its stage form",
    "events_submission_asset_guard": "the file belongs to the submission's team",
    "events_template_ownership": "the artwork or template belongs to the event",
    "evidence_photo_key_reservation": "photos are kept live; a lost row's key stays its own",
    "finance_mandatory_envelope_guard": "payout details are sealed with a key this space holds",
    "finance_policy_revision_guard": "the retention days are in range",
    "inventoryproduct_search_vector_trg_fn": "computes a search column",
    "machine_search_vector_trg_fn": "computes a search column",
    "payments_document_guard": "documents are kept live; a lost one must match its payment",
    "payments_manual_refund_guard": "refunds are kept live; a lost one must fit its payment",
}
# Guards that read a restorable table inserted later than their own, reviewed one by one: a row that is
# not there yet passes, belongs to another branch of a shared function, or its pointer is set afterwards.
READS_A_LATER_TABLE = POINTER_SET_AFTERWARDS | {
    "booking_website_integrity", "event_website_integrity", "event_website_owner_window",
    "events_applicationdecision_scope_guard",       # an absent application is not compared
    "events_peopleschoice_scope_guard", "events_project_pii_fence", "events_stage_scope_guard",
    "events_submission_asset_guard",
    "payments_document_guard",                      # kept live: re-inserted only if a document was lost
}


def decided(function):
    return (function in HONOURS_RESTORE or function in POINTER_SET_AFTERWARDS or function in FACTS_IN_THE_ROW
            or function.startswith("pii_fence_") or function.endswith(SAME_OWNER_SUFFIXES + PII_FENCE_SUFFIXES))
