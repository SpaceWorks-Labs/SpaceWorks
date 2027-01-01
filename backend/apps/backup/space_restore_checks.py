"""Further things apply would refuse or change, asked by the preview too: damaged files in the backup,
loan links that would no longer match the restored records, and station devices that lose their access.
"""

from django.apps import apps
from django.utils.translation import gettext

from .digests import sha256_file
from .space_restore_org_cards import left_out_files
from .space_restore_plan import SpaceRestoreError
from .space_restore_users import UserRemap

NAMED = 5


def damaged_files(archive):
    """{count, names}: files the backup lists that are not there or do not have their recorded hash.

    Each file is read in pieces. Only the storage names are reported, never anything out of a file.
    """
    left_out = left_out_files(archive)
    names = []
    for item in archive.objects():
        if item.get("retention_state") == "expired" or (item["bucket_kind"], item["key"]) in left_out:
            continue
        path = archive.object_path(item)
        if not path.is_file() or sha256_file(path) != item["sha256"]:
            names.append(item["key"])
    return {"count": len(names), "names": names[:NAMED]}


def require_sound_files(archive):
    damaged = damaged_files(archive)
    if damaged["count"]:
        raise SpaceRestoreError("archive_files_damaged", gettext(
            "Files in the backup are damaged or missing (%(count)s, for example %(names)s). "
            "Choose another restore point. Nothing was changed."
        ) % {"count": damaged["count"], "names": ", ".join(damaged["names"])})


def loan_links_refused():
    return SpaceRestoreError("loan_context_invalid", gettext(
        "A loan that is linked to an event or a booking would not match the restored records. "
        "Change or remove that link, then make a new preview. Nothing was changed."
    ))


def mismatched_loan_links(makerspace, archive):
    """Blocking rows for event links of loans: they stay as they are live, while the request and the
    registration they name go back to the backup's. The same rule is proved on the rows after the insert."""
    if not apps.is_installed("apps.events"):
        return []
    from apps.accounts.loan_context_identity import borrower_aliases
    from apps.accounts.models import User

    contexts = apps.get_model("events", "EventLoanContext")._base_manager.filter(
        makerspace_id=makerspace.pk, participant_registration__isnull=False,
    ).select_related("request", "participant_registration")
    users = UserRemap(makerspace, archive, read_only=True)
    requests, registrations = (_returning(archive, label, users)
                               for label in ("hardware_requests.HardwareRequest", "events.EventRegistration"))
    blocked = []
    for row in contexts.iterator(chunk_size=500):
        request = requests.get(row.request_id)
        registration = registrations.get(row.participant_registration_id)
        requester = request["requester"] if request else row.request.requester_id
        member = registration["member"] if registration else row.participant_registration.member_id
        event = registration["event"] if registration else row.participant_registration.event_id
        borrower = User._base_manager.filter(pk=requester).first()
        try:
            fits = event == row.event_id and borrower is not None and member in borrower_aliases(borrower)
        except (ValueError, RuntimeError):
            fits = False
        if not fits:
            blocked.append({"model": "events.EventLoanContext", "pk": str(row.pk), "field": "participant_registration",
                            "references": "events.EventRegistration", "reason": "loan_context"})
    return blocked


def _returning(archive, label, users):
    """{pk: fields} of the backup's rows of a type, with the people they will name after the restore."""
    model = apps.get_model(label)
    return {model._meta.pk.to_python(row["pk"]): users.remap(model, row)["fields"]
            for row in archive.rows(label)}


def stations_to_set_up(makerspace):
    """Station devices whose link and PIN stop working, because a restore revokes them."""
    from apps.makerspaces.models_stations import StationCredential

    return StationCredential.objects.filter(station__makerspace=makerspace, is_enabled=True).count()
