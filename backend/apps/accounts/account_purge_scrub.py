"""Tenant-local identity copies. Use save() so scoped PII envelopes are rewritten.

Rows are read through ``backup.capture_managers.every_row`` (both membership tracks).
It scrubs the person AND each shell merged into them (``aliases``); a shell's profile
objects are journalled under the person (``journal_user``) so one drain and one progress
row cover them. B2's per-space restore re-runs it for erased accounts, shells included.
"""

from django.conf import settings
from django.db.models import Q

from apps.accounts.account_deletion_discovery import _model
from apps.accounts.erasure_catalog import scrub_catalogued
from apps.accounts.models_account_purge import AccountPurgeObject
from apps.backup.capture_managers import every_row
from apps.inventory import public_image_storage
from apps.makerspaces.account_profile_purge import without_account_held
from apps.makerspaces.profile_images import is_account_key


def _rows(label, **filters):
    model = _model(label)
    return every_row(model).filter(**filters) if model is not None else ()


def _owned(label, owner, typed, makerspace_id, space="makerspace"):
    """Rows of one kind that name the account, or that it made without signing in (``typed``, decision 2334)."""
    model = _model(label)
    if model is None:
        return ()
    return every_row(model).filter(owner | Q(pk__in=typed.get(label, ())), **{f"{space}_id": makerspace_id})


def _scrub(rows, values):
    for row in rows:
        fields = values(row) if callable(values) else values
        for field, value in fields.items():
            setattr(row, field, value)
        row.save(update_fields=list(fields))


def _imported_rows(user, makerspace_id):
    """Rows of an old member list that were matched to the person by their invitation, not yet by a membership."""
    from apps.makerspaces.membership_erasure import IMPORTED_BLANKS
    _scrub(_rows("makerspaces.ImportedMember", invitation__user=user, makerspace_id=makerspace_id), IMPORTED_BLANKS)


def _minor_records(user, makerspace_id):
    """The birth date and the guardian's contacts go. The account stays marked as a minor (fail closed), and the
    guardian's name stays only next to a consent they signed: the database keeps that evidence unchanged."""
    _scrub(_rows("makerspaces.MinorProfile", user=user, makerspace_id=makerspace_id), lambda row: {
        "declared_under_age": row.declared_under_age or bool(row.date_of_birth), "date_of_birth": "",
        "guardian_name": row.guardian_name if row.consents.exists() else "",
        "guardian_email": "", "guardian_phone": "",
    })
    # As someone else's guardian only their own details go; the child's birth date and minor status stay.
    _scrub(_rows("makerspaces.MinorProfile", guardian_user=user, makerspace_id=makerspace_id), lambda row: {
        "guardian_name": row.guardian_name if row.consents.exists() else "",
        "guardian_email": "", "guardian_phone": "",
    })


def _invitation_requests(makerspace_id, own):
    """Public "invite me" forms name no account; only one with an address the person confirmed is theirs (2287)."""
    if not own:
        return
    rows = _rows("makerspaces.InvitationRequest", makerspace_id=makerspace_id)
    _scrub([row for row in rows if own.owns(row.email, row.created_at)],
           {"name": "", "email": "", "phone": "", "message": ""})


def scrub_email_logs(user, makerspace_id, own):
    """Mails to the account, and mails logged without one that went to an address it had confirmed then."""
    rows = _rows("integrations.EmailLog", makerspace_id=makerspace_id)
    values = {"to_email": "", "subject": "", "text_body": "", "html_body": "",
              "provider_message_id": ""}
    if makerspace_id is None:
        # Platform logs have no tenant DEK and are excluded from scoped encryption.
        # Read their keyless address projection only for ownership matching; the
        # strict mapped reader correctly refuses persisted non-envelope values.
        for pk, recipient_id, to_email, when in rows.values_list("pk", "recipient_id", "to_email", "created_at").iterator():
            if recipient_id == user.pk or (recipient_id is None and own and own.owns(to_email, when)):
                _scrub(rows.filter(pk=pk), values)
        return
    # Tenant to_email is ciphertext at rest; match only authenticated model reads.
    for row in rows.iterator():
        if row.recipient_id == user.pk or (row.recipient_id is None and own and own.owns(row.to_email, row.created_at)):
            _scrub([row], values)


def _profiles(user, makerspace_id, journal_user):
    for profile in _rows("makerspaces.MemberProfile", membership__user=user,
                         membership__makerspace_id=makerspace_id):
        keys = [profile.avatar_key, *profile.projects.values_list("image_key", flat=True)]
        # An `account/<user_id>/` key is left out only when an account row names it, because the
        # account-profile purge deletes what those rows name. A moved profile has no account row here.
        own = {k for k in keys if is_account_key(k)}
        held = own - set(without_account_held(own))
        for key in {k for k in keys if k} - held:
            # A missing object has no bytes to account for. A storage outage raises
            # and rolls back, leaving both the owning row and its key for a retry.
            # An account key was never charged to a space, so no quota is given back for it.
            size = 0 if key in own else public_image_storage.object_size(key)
            AccountPurgeObject.objects.get_or_create(
                user=journal_user, makerspace_id=makerspace_id, bucket=settings.PUBLIC_IMAGE_BUCKET,
                object_key=key, defaults={"size_bytes": size or 0},
            )
        profile.delete()


def _import_jobs(user, makerspace_id):
    """Decision 2066: an erased account's import uploads and parsed rows go now, not at the 30-day sweep.

    The object is deleted before the field is cleared; a storage error raises and rolls the tenant
    scrub back, so a row never claims its file is gone while the object still exists. Counts,
    status, mapping and outcome stay (third-party text in rows the sweep has not reached is the
    30-day sweep's). Member imports are synchronous and persist no job.
    """
    jobs = _rows("admin_api.BulkImportJob", actor=user, makerspace_id=makerspace_id)
    if not hasattr(jobs, "filter"):
        return
    erased = 0
    for job in jobs.filter(~Q(upload="") | ~Q(rows=[])).select_for_update().order_by("pk"):
        if job.upload:
            from apps.admin_api.tasks import _delete_import_upload
            _delete_import_upload(job.upload)
        job.upload, job.rows = "", []
        job.save(update_fields=["upload", "rows", "updated_at"])
        erased += 1
    if erased:
        from apps.audit import services as audit
        from apps.makerspaces.models import Makerspace
        audit.record(None, "bulk_import.payload_erased", makerspace=Makerspace.objects.get(pk=makerspace_id),
                     meta={"count": erased})


def scrub_tenant(user, makerspace_id, *, username, own=None, journal_user=None, aliases=True):
    """Scrub ``user``'s copies in one tenant, then (``aliases``) every shell merged into them.

    ``own`` holds the addresses they proved; it covers the shells, whose own address was scrubbed at merge."""
    from apps.accounts.address_records import pks_to_erase
    from apps.integrations.messaging.purge import purge_user
    typed = pks_to_erase(own, makerspace_id)  # before anything is blanked
    purge_user(user, makerspace_id)
    _profiles(user, makerspace_id, journal_user or user)
    _import_jobs(user, makerspace_id)
    # A loan taken without signing in names nobody afterwards, not this account; its lookup key is made of the address.
    _scrub(_owned("hardware_requests.HardwareRequest", Q(requester=user), typed, makerspace_id), lambda row: {
        "requester_contact_email": "", "requester_contact_phone": "",
        **({"requester_username": username, "requester_name": ""} if row.requester_id == user.pk else
           {"requester_username": "", "requester_name": "Deleted member", "anonymous_payload_fingerprint": ""}),
    })
    _scrub(_owned("bookings.Booking", Q(member=user), typed, makerspace_id, "space__makerspace"), lambda row: {
        "name": "Deleted member", "email": f"deleted+{row.pk}@invalid.invalid",
        "phone": "Deleted", "note": "", "custom_answers": None,
    })
    _scrub(_owned("events.EventRegistration", Q(member=user), typed, makerspace_id, "event__makerspace"), lambda row: {
        "name": "Deleted member", "email": f"deleted+{row.pk}@invalid.invalid",
        "phone": "", "custom_answers": None,
    })
    # `collected_by` is the staff member who handed the job over; the name belongs to the job's owner.
    _scrub(_owned("machines.MachineServiceRequest", Q(member=user) | Q(member__isnull=True, requester=user), typed,
                  makerspace_id),
           {"requester_name": "", "contact_email": "", "contact_phone": "", "collected_by_name": ""})
    requests = _rows("makerspaces.MembershipRequest", user=user, makerspace_id=makerspace_id)
    from apps.makerspaces import membership_answer_audit
    for row in requests:  # REVIEW-960 F8: an erasure of answers is an answers change; keys only, never values
        if row.application_answers:
            membership_answer_audit.record_change(None, row, row.application_answers, None, via="account_purge")
    _scrub(requests, {
        "invite_email": "", "application_answers": None,
    })
    from apps.makerspaces import application_files_erase  # decision 989: the applicant's uploaded documents
    application_files_erase.erase_for_user(makerspace_id, user, reason="account_purge")
    from apps.makerspaces.membership_erasure import erase_space_records  # as the member's own per-space erasure does
    from apps.member_answers.purge import erase_for_membership  # join package: the durable per-membership answers
    for membership in _rows("makerspaces.MakerspaceMembership", user=user, makerspace_id=makerspace_id):
        erase_for_membership(membership, via="account_purge")
        erase_space_records(membership)
    _imported_rows(user, makerspace_id)
    _minor_records(user, makerspace_id)
    _invitation_requests(makerspace_id, own)
    scrub_catalogued(user, makerspace_id, typed=typed)
    from apps.card_designs.erasure import erase_for_user  # ID cards, their files and wallet passes
    erase_for_user(user, makerspace_id, event_cards=typed.get("events.EventIdCard", ()))
    scrub_email_logs(user, makerspace_id, own)
    attempts = _model("integrations.PushDeliveryAttempt")
    if attempts is not None:
        # The recipient snapshot still owns history after device reassignment.
        every_row(attempts).filter(Q(recipient=user) | Q(push_device__user=user),
                                delivery_log__makerspace_id=makerspace_id).delete()
    # CASCADE removes member deliveries through either the inbox row or device,
    # including rows whose other endpoint now belongs to a different account.
    for label in ("integrations.PushDevice", "notifications.NotificationInboxRow", "notifications.BrowserFirebaseRegistration"):
        rows = _rows(label, user=user, makerspace_id=makerspace_id)
        if hasattr(rows, "delete"):
            rows.delete()
    if aliases:
        from apps.accounts.account_deletion_discovery import aliases as merged
        for shell in merged(user)[1:]:
            # Without ``own``: recipient-linked rows still match.
            scrub_tenant(shell, makerspace_id, username=username,
                         journal_user=journal_user or user, aliases=False)
