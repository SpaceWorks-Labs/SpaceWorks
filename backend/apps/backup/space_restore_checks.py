"""Further things apply would refuse or change, asked by the preview too: loan links that would no longer
match the restored records, and station devices that lose their access.
"""

from django.apps import apps
from django.utils.translation import gettext

from .space_restore_plan import SpaceRestoreError
from .space_restore_users import UserRemap

NAMED = 5
LINK = "events.EventLoanContext"


def loan_links_refused():
    return SpaceRestoreError("loan_context_invalid", gettext(
        "A loan that is linked to an event or a booking would not match the restored records. "
        "Change or remove that link, then make a new preview. Nothing was changed."
    ))


def mismatched_loan_links(makerspace, archive, planned):
    """Blocking rows for event links of loans that the restored request and registration would not match.

    The links are a restored type: those of the backup come back. An older backup without them keeps the
    live ones, except where the request goes too. The same rule is proved on the rows after the insert.
    """
    if not apps.is_installed("apps.events"):
        return []
    from apps.accounts.loan_context_identity import borrower_aliases
    from apps.accounts.models import User

    users = UserRemap(makerspace, archive, read_only=True)
    loan_requests, registrations = (_returning(archive, label, users)
                               for label in ("hardware_requests.HardwareRequest", "events.EventRegistration"))
    blocked = []
    for pk, request_id, event_id, registration_id in _loan_links(makerspace, archive, planned, loan_requests):
        request = loan_requests.get(request_id) or _live("hardware_requests.HardwareRequest", request_id, "requester")
        registration = registrations.get(registration_id) or _live(
            "events.EventRegistration", registration_id, "member", "event")
        if request is None or registration is None:
            continue  # the reference itself is refused by the walk
        borrower = User._base_manager.filter(pk=request["requester"]).first()
        try:
            fits = (str(registration["event"]) == str(event_id) and borrower is not None
                    and int(registration["member"] or 0) in borrower_aliases(borrower))
        except (ValueError, RuntimeError):
            fits = False
        if not fits:
            blocked.append({"model": LINK, "pk": str(pk), "field": "participant_registration",
                            "references": "events.EventRegistration", "reason": "loan_context"})
    return blocked


def _loan_links(makerspace, archive, planned, loan_requests):
    """(pk, request, event, registration) of every link with a registration that is there after the restore."""
    model = apps.get_model(LINK)
    key = model._meta.pk.to_python
    if archive.carries(LINK):
        skipped = planned.skipped.get(LINK, set())
        for row in archive.rows(LINK):
            fields = row["fields"]
            if key(row["pk"]) not in skipped and fields.get("participant_registration"):
                yield (row["pk"], int(fields["request"]), fields.get("event"),
                       int(fields["participant_registration"]))
        return
    live = model._base_manager.filter(makerspace_id=makerspace.pk, participant_registration__isnull=False)
    replaced = "hardware_requests.HardwareRequest" in archive.replaced_labels()
    for row in live.values_list("pk", "request_id", "event_id", "participant_registration_id").iterator(500):
        if not replaced or row[1] in loan_requests:
            yield row


def _live(label, pk, *names):
    model = apps.get_model(label)
    return model._base_manager.filter(pk=pk).values(*names).first()


def _returning(archive, label, users):
    """{pk: fields} of the backup's rows of a type, with the people they will name after the restore."""
    model = apps.get_model(label)
    return {model._meta.pk.to_python(row["pk"]): users.remap(model, row)["fields"]
            for row in archive.rows(label)}


def stations_to_set_up(makerspace):
    """Station devices whose link and PIN stop working, because a restore revokes them."""
    from apps.makerspaces.models_stations import StationCredential

    return StationCredential.objects.filter(station__makerspace=makerspace, is_enabled=True).count()
