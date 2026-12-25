"""People's pictures in a one-space copy (aud-security r4 R3).

``MemberProfile.avatar_key`` names the picture of the person's ACCOUNT. The person may change or remove it at any
time: that is no change of the space, so the space's closed gate does not stop it, and the old file goes at once. A
picture that went between the snapshot and the copy is therefore left out, named in the manifest, and emptied in the
archived row, so a restore never points at a file that is not there. Every other missing file still fails the copy.
"""

import json
import logging

from apps.backup import storage

logger = logging.getLogger(__name__)
_ROWS = "makerspaces_memberprofile.json"
_KIND = "public_image"


def capture_space_objects(root, object_keys, modes, capture):
    """``(manifest, pictures no longer there)`` of a one-space copy; ``capture`` is ``capture_objects``."""
    rows_file = root / "tenant" / _ROWS
    rows = json.loads(rows_file.read_text(encoding="utf-8")) if rows_file.exists() else []
    named = {row["fields"].get("avatar_key") for row in rows} - {None, ""}
    files = object_keys.get(_KIND, {})
    pictures = {key: files[key] for key in sorted(named & set(files))}
    others = {**object_keys, _KIND: {key: facts for key, facts in files.items() if key not in pictures}}
    # Pictures first: the shorter they wait after the snapshot, the fewer have gone.
    manifest, gone = [], set()
    for key, facts in pictures.items():
        try:
            manifest += capture(root / "objects", {_KIND: {key: facts}}, modes)
        except storage.BackupObjectMissing:
            gone.add(key)
    manifest += capture(root / "objects", others, modes)
    if gone:
        for row in rows:
            if row["fields"].get("avatar_key") in gone:
                row["fields"]["avatar_key"] = ""
        rows_file.write_text(json.dumps(rows, sort_keys=True), encoding="utf-8")
        logger.info("backup_pictures_no_longer_there", extra={"total": len(gone)})
    return manifest, [{"bucket_kind": _KIND, "key": key, "reason": "picture no longer there"} for key in sorted(gone)]
