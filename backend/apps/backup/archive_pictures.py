"""People's pictures in a one-space copy (aud-security r4 R3).

``MemberProfile.avatar_key`` names the picture of the person's ACCOUNT. The person may change or remove it at any
time: that is no change of the space, so the space's closed gate does not stop it, and the old file goes at once. A
picture that went between the snapshot and the copy is therefore left out, named in the manifest, and emptied in the
archived row, so a restore never points at a file that is not there. Any other missing file follows ``lost_files``.

``MemberProject.image_key`` is the same: the account took over the picture of the older project row, which still names it.
"""

import json
import logging

from apps.backup import storage
from apps.backup.lost_files import capture_what_is_there, refuse_if_mostly_gone

logger = logging.getLogger(__name__)
#: The columns of a space that name a picture of a person's account. A move uses them too.
PICTURE_COLUMNS = {"makerspaces.MemberProfile": "avatar_key", "makerspaces.MemberProject": "image_key"}
_KIND = "public_image"


def copy_pictures(keys, copy):
    """``copy(key)`` each picture; answer the facts of those no longer there. A one-space backup and a move share this."""
    gone = []
    for key in sorted(keys):
        try:
            copy(key)
        except storage.BackupObjectMissing:
            gone.append({"bucket_kind": _KIND, "key": key, "reason": "picture no longer there"})
    if gone:
        logger.info("backup_pictures_no_longer_there", extra={"total": len(gone)})
    return gone


def capture_space_objects(root, object_keys, modes, capture, lost):
    """``(manifest, pictures no longer there)`` of a one-space copy; ``capture`` is ``capture_objects``.

    Any other file the store no longer has is added to ``lost`` (``lost_files``).
    """
    tables = []
    for label, column in PICTURE_COLUMNS.items():
        path = root / "tenant" / f"{label.lower().replace('.', '_')}.json"
        if path.exists():
            tables.append((path, column, json.loads(path.read_text(encoding="utf-8"))))
    named = {row["fields"].get(column) for _path, column, rows in tables for row in rows} - {None, ""}
    files = object_keys.get(_KIND, {})
    pictures = named & set(files)
    others = {**object_keys, _KIND: {key: facts for key, facts in files.items() if key not in pictures}}
    # Pictures first: the shorter they wait after the snapshot, the fewer have gone.
    manifest = []
    missing = copy_pictures(
        pictures, lambda key: manifest.extend(capture(root / "objects", {_KIND: {key: files[key]}}, modes)))
    gone = {fact["key"] for fact in missing}
    manifest += capture_what_is_there(root / "objects", others, modes, capture, lost)
    refuse_if_mostly_gone(manifest, lost)
    for path, column, rows in tables:
        hit = [row["fields"] for row in rows if row["fields"].get(column) in gone]
        for fields in hit:
            fields[column] = ""
        if hit:
            path.write_text(json.dumps(rows, sort_keys=True), encoding="utf-8")
    return manifest, missing
