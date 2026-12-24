"""A draft of the ``--decisions`` file, for the operator to fill in (decision 2318).

It holds one entry for every archived person, by number and masked address. Every choice is empty on
purpose: the operator decides, and the import refuses a file that still has an empty choice.
"""

import hmac
import json
import os
from pathlib import Path

from django.utils.translation import gettext

from apps.backup.digests import sha256_file

from .archive_abort import refuse_aborted_archive
from .models_import_job import ImportIdentityDecision
from .selfhost_move_import import SelfHostImportError

CHOICES = {
    "identity_resolution": ImportIdentityDecision.IdentityResolution.values,
    "membership_disposition": ImportIdentityDecision.MembershipDisposition.values,
}
LINK = ImportIdentityDecision.IdentityResolution.LINK_EXISTING
SHOWN = 20


def write_decisions_draft(actor, archive, sha256, path):
    """Read the people of the archive and write the draft. Nothing is imported or stored on the server."""
    from apps.makerspaces.serializers_guest_passes import masked_email

    from .archive_stream import PortableArchive
    from .import_staging import decrypted_archive
    from .services_import_job import _require_superadmin

    _require_superadmin(actor)
    refuse_aborted_archive(sha256)
    if not hmac.compare_digest(sha256_file(archive), sha256):
        raise SelfHostImportError("archive_mismatch", gettext("The file does not match this checksum."))
    with decrypted_archive(archive) as (root, _carried):
        people = [{
            "source_user_id": str(row["id"]), "masked_email": masked_email(row.get("email")),
            "identity_resolution": "", "membership_disposition": "",
            "target_user_id": None, "grant_staff_roles": None,
        } for row in PortableArchive(root).rows("accounts.User")]
    _write_private(Path(path), json.dumps(people, indent=2) + "\n")
    return len(people)


def _write_private(path, text):
    try:
        # O_EXCL never opens a file or a link that is already there.
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        raise SelfHostImportError("draft_exists", gettext(
            "There is already a file at %(path)s. Choose another name; nothing was changed.") % {"path": path}) from None
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as target:
            target.write(text)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def require_complete_decisions(decisions):
    """Name every person whose choice is empty or unknown, before anything is copied or created."""
    if not isinstance(decisions, list) or not all(isinstance(item, dict) for item in decisions):
        raise SelfHostImportError("decisions_invalid", gettext("The decisions file must be a JSON list of people."))
    open_choices = []
    for item in decisions:
        fields = _open_fields(item)
        if fields:
            open_choices.append(f"{item.get('source_user_id') or '?'} ({', '.join(fields)})")
    if open_choices:
        more = len(open_choices) - SHOWN
        shown = "; ".join(open_choices[:SHOWN]) + (f"; +{more}" if more > 0 else "")
        raise SelfHostImportError("decisions_incomplete", gettext(
            "The decisions file still needs a choice for these people: %(people)s. Nothing was imported.")
            % {"people": shown})


def _open_fields(item):
    fields = [name for name, allowed in CHOICES.items() if item.get(name) not in allowed]
    if not item.get("source_user_id"):
        fields.insert(0, "source_user_id")
    if item.get("identity_resolution") == LINK:
        if item.get("target_user_id") in (None, ""):
            fields.append("target_user_id")
        # Left out means no, as before; the draft's null is a question nobody has answered yet.
        if "grant_staff_roles" in item and not isinstance(item["grant_staff_roles"], bool):
            fields.append("grant_staff_roles")
    return fields
