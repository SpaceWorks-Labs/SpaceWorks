"""A draft of the ``--decisions`` file, for the operator to fill in (decisions 2318 and 2340).

It names its archive and holds one entry for every archived person, by number and masked address. Every
choice is empty on purpose: the operator decides, and the import refuses a file with an empty choice.
"""

import hmac
import json
import os
from pathlib import Path

from django.utils.translation import gettext

from apps.backup.digests import sha256_file

from .archive_abort import refuse_aborted_archive
from .decisions_check import address_holders, holder_text, signs_in_ids
from .selfhost_move_import import SelfHostImportError


def write_decisions_draft(actor, archive, sha256, path):
    """Write the draft; return how many people it has, and notes on the addresses, by number only.

    Nothing is imported or stored on the server.
    """
    from apps.makerspaces.serializers_guest_passes import masked_email

    from .archive_stream import PortableArchive
    from .import_staging import decrypted_archive
    from .services_import_job import _require_superadmin

    _require_superadmin(actor)
    refuse_aborted_archive(sha256)
    if not hmac.compare_digest(sha256_file(archive), sha256):
        raise SelfHostImportError("archive_mismatch", gettext("The file does not match this checksum."))
    with decrypted_archive(archive) as (root, _carried):
        portable = PortableArchive(root)
        rows = list(portable.rows("accounts.User"))
        notes = _shared_addresses(rows, signs_in_ids(portable))
    notes += [holder_text(number, *holder) for number, holder in address_holders(rows).items()]
    people = [{
        "source_user_id": str(row["id"]), "masked_email": masked_email(row.get("email")),
        "identity_resolution": "", "membership_disposition": "",
        "target_user_id": None, "grant_staff_roles": None, "without_address": False,
        "other_address": False,
    } for row in rows]
    _write_private(Path(path), json.dumps({"archive": sha256, "people": people}, indent=2) + "\n")
    return len(people), notes


def _shared_addresses(rows, signs_in):
    """Two masked addresses look alike, so say which entry has the account. By number only."""
    groups = {}
    for row in rows:
        if row.get("email"):
            groups.setdefault(row["email"].strip().lower(), []).append(str(row["id"]))
    notes = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        holders = [number for number in ids if number in signs_in]
        advice = (f"Only {holders[0]} signs in with it: link that one, if any, and choose create_walk_in for the rest."
                  if len(holders) == 1 else "Link at most one of them, and choose create_walk_in for the rest.")
        notes.append(f"Entries {', '.join(ids)} have the same address. {advice}")
    return notes


def _write_private(path, text):
    try:
        # O_EXCL: never a file that is there; 0600 from the first byte, so nobody else can read it.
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
