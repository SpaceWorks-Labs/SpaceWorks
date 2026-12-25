"""The archive holds as many rows of each kind as its exporter counted (B08-r3 F4).

Encryption and checksums catch damage on the way. They do not catch an exporter that left rows out, and such
a gap would later look like a record that was deleted at the source. Together with the check that every
archived row was written, resolved or dropped (`verification._verify_counts`), this accounts for each row the
old space counted.
"""
import csv

from apps.data_export.archive import configure_portable_csv_reader

from .archive_stream import PORTABLE_DATASETS
from .insertion_errors import ArchiveFormatError

MANIFEST = "migration-manifest.json"


def require_every_counted_row(archive):
    """Refuse an archive whose files disagree with its manifest, before anything is written."""
    if not (archive.root / MANIFEST).is_file():
        return
    counted = archive.json(MANIFEST).get("row_counts")
    if not isinstance(counted, dict) or not all(type(count) is int for count in counted.values()):
        raise ArchiveFormatError("The archive does not say how many rows each file holds.")
    known = {dataset.path for dataset in PORTABLE_DATASETS.values()}
    if unknown := sorted(path for path, count in counted.items() if count and path not in known):
        raise ArchiveFormatError(f"This server cannot import these files of the archive: {', '.join(unknown)}.")
    differences = [
        f"{path} (counted {counted.get(path, 0)}, found {found})"
        for path in sorted(known) if (found := _rows(archive.root / path)) != counted.get(path, 0)
    ]
    if differences:
        raise ArchiveFormatError(
            "The archive is incomplete: its row counts differ from its files. " + "; ".join(differences) + ".")


def _rows(path):
    if not path.is_file():
        return 0
    configure_portable_csv_reader()
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return max(sum(1 for _row in csv.reader(handle, strict=True)) - 1, 0)  # the first row names the columns
    except (csv.Error, UnicodeError) as exc:
        raise ArchiveFormatError(f"Invalid archive CSV in {path.name}.") from exc
