"""`*_key` fields added after the main classification list that are NOT object-storage pointers.

Kept beside `archive_objects.NON_OBJECT_KEY_FIELDS` (which unions this set) so that file stays under the size ceiling.
`tests/backup/test_object_field_coverage.py` fails until every new `*_key` field is classified here or there.
"""

EXTRA_NON_OBJECT_KEY_FIELDS = frozenset({
    # A Firebase web API key typed into the OIDC provider form: a public client identifier, never a bucket locator.
    ("accounts.OidcProvider", "firebase_api_key"),
    # Logical identity strings: a form's stable identity, an eligibility rule's item selector (empty = the space
    # default), a hidden skill's name and a member answer's question id. None names a stored object.
    ("forms_quiz.FormVersion", "form_key"),
    ("groupings.EligibilityPolicy", "item_key"),
    ("makerspaces.ShowcaseHide", "skill_key"),
    ("member_answers.MemberAnswer", "question_key"),
    # Replay identifiers for direct returns and pledge creation.
    ("hardware_requests.ReturnEvent", "direct_operation_key"),
    ("payments.DonationPledge", "idempotency_key"),
    # Digest of the provider payment identifier used to anchor a refund to its capture.
    ("payments.Refund", "capture_payment_key"),
    # Replay identifiers for command submissions, shelf checks and announcements.
    ("devices.AdapterCommand", "submission_key"),
    ("devices.ShelfCheck", "submission_key"),
    ("space_controls.PlatformAnnouncement", "submission_key"),
    # The report definition selector and the display provisioning credential.
    ("operations.ReportExportJob", "report_key"),
    ("presence.DisplayScreen", "provision_key"),
    # Fingerprint of an invited address and its space, so the same person is found again. No stored object.
    ("makerspaces.GuestPassInvite", "invite_key"),
})

# A reserved upload of these has no file before `promoted_at` is set: no capture takes one, and its row does not move.
PROMOTED_ONLY = frozenset({"events.EventCertificateArtwork", "events.EventCertificateLibraryArtwork"})
