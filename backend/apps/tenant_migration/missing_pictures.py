"""People's pictures in a move: the rule of the one-space backup (``apps.backup.archive_pictures``), B08-r3 F5.

Member profiles and older project rows name pictures of the person's account. The person may change one while the
space is still, and the old file goes at once. That picture is left out, named in the archive, and empty in the
archived row. Every other missing file still fails the export.
"""
import csv
import json

from django.apps import apps

from apps.backup.archive_pictures import PICTURE_COLUMNS
from apps.data_export.archive import configure_portable_csv_reader

from .archive_stream import PORTABLE_DATASETS

MEMBER = "objects/missing_pictures.json"
_SPACE = {"makerspaces.MemberProfile": "membership__makerspace_id",
          "makerspaces.MemberProject": "profile__membership__makerspace_id"}


def _filled(makerspace_id, using="default"):
    """``(column, rows of the space that name a picture in it)``."""
    for label, column in PICTURE_COLUMNS.items():
        rows = apps.get_model(label)._base_manager.using(using).filter(**{_SPACE[label]: makerspace_id})
        yield column, rows.exclude(**{column: ""})


def space_pictures(makerspace_id):
    return {key for column, rows in _filled(makerspace_id) for key in rows.values_list(column, flat=True)}


def left_out_count(root):
    """How many pictures the export of this archive left out, for the import report."""
    path = root / MEMBER
    return len(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else 0


def leave_out(root, facts):
    """Name the pictures that went and empty them in the exported rows; a database image has no such files."""
    gone = {fact["key"] for fact in facts}
    (root / MEMBER).write_text(json.dumps(facts, sort_keys=True), encoding="utf-8")
    configure_portable_csv_reader()
    for label, column in PICTURE_COLUMNS.items():
        path = root / PORTABLE_DATASETS[label].path
        if path.is_file():
            _empty(path, column, gone)


def _empty(path, column, gone):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        columns, rows = reader.fieldnames, list(reader)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows({**row, column: "" if row[column] in gone else row[column]} for row in rows)


def empty_uncaptured(makerspace_id, using, ledger):
    """The same for a restored database image: only a picture may have gone since, so no other row is touched."""
    captured = {item["key"] for item in ledger if item["bucket_kind"] == "public_image"}
    return sum(rows.exclude(**{f"{column}__in": captured}).update(**{column: ""})
               for column, rows in _filled(makerspace_id, using))
