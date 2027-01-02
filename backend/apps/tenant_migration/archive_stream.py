"""Bounded readers and database-field coercion for decrypted PORTABLE archives."""

import csv
import json
from pathlib import Path

from django.db import models

from apps.data_export.archive import configure_portable_csv_reader
from apps.data_export.datasets import DATASETS
from apps.data_export.types import Fidelity

from .insertion_errors import ArchiveFormatError


PORTABLE_DATASETS = {
    dataset.model: dataset
    for dataset in DATASETS.values()
    if dataset.fidelity is Fidelity.PORTABLE
}


# label -> (columns the previous format lacks, columns only the previous format has).
PREVIOUS_FORMAT_DRIFT = {
    "accounts.User": (frozenset(), frozenset({"staff_makerspace_id"})),
    "makerspaces.MakerspaceMembership": (frozenset({"track"}), frozenset()),
}
LEGACY_USER_STANDING_COLUMNS = frozenset({"access_status", "restriction_reason"})


class PortableArchive:
    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_dir():
            raise ArchiveFormatError("The decrypted archive directory does not exist.")
        self._staff_context = None

    def _staff(self):
        from .portable_staff import StaffArchiveContext
        if self._staff_context is None:
            self._staff_context = StaffArchiveContext(self)
        return self._staff_context

    @property
    def staff_user_ids(self):
        return frozenset(self._staff().staff_users)

    def rows(self, model_label):
        staff = self._staff()
        for row in self.raw_rows(model_label):
            yield staff.decorate(model_label, row)

    def raw_rows(self, model_label):
        dataset = PORTABLE_DATASETS.get(model_label)
        if dataset is None:
            raise ArchiveFormatError(f"No PORTABLE dataset exists for {model_label}.")
        path = self.root / dataset.path
        if not path.is_file():
            from .public_page_legacy import missing_dataset_allowed
            if missing_dataset_allowed(self, model_label):
                return
            raise ArchiveFormatError(f"Archive dataset is missing: {dataset.path}.")
        with path.open(encoding="utf-8", newline="") as handle:
            configure_portable_csv_reader()
            reader = csv.DictReader(handle, strict=True)
            try:
                expected = {column.name for column in dataset.columns}
                header = reader.fieldnames or ()
                actual = set(header)
                if len(header) != len(actual):
                    raise ArchiveFormatError(f"Duplicate archive columns in {dataset.path}:1.")
                if model_label == "accounts.User" and actual.isdisjoint(LEGACY_USER_STANDING_COLUMNS):
                    expected -= LEGACY_USER_STANDING_COLUMNS
                previous_format = self._previous_format_columns(model_label, expected, actual)
                if actual != expected and not previous_format:
                    from .public_page_legacy import missing_columns_allowed
                    if actual - expected or not missing_columns_allowed(self, model_label, expected - actual):
                        raise ArchiveFormatError(
                            f"Archive columns drifted for {model_label}; "
                            f"missing={sorted(expected - actual)}, extra={sorted(actual - expected)}."
                        )
                # Only Format 1 columns get blanks for portable_staff. Legacy
                # public-page columns remain absent for row_planning to reconstruct.
                missing = {name: "" for name in expected - actual} if previous_format else {}
                rows = _validated_csv_rows(reader, dataset.path)
                if model_label == "accounts.User":
                    from .archive_user_lifecycle import lifecycle_rows

                    rows = lifecycle_rows(self, rows)
                yield from ({**missing, **row} for row in rows)
            except (csv.Error, UnicodeError) as exc:
                raise ArchiveFormatError(f"Invalid archive CSV in {dataset.path}:{max(reader.reader.line_num, 1)}.") from exc

    def format_version(self):
        if not hasattr(self, "_format_version"):
            path = self.root / "migration-manifest.json"
            self._format_version = (self.json("migration-manifest.json").get("format_version")
                                    if path.is_file() else None)
        return self._format_version

    def _previous_format_columns(self, model_label, expected, actual):
        """Format 1 (one version back, Q11): before one account per person the user rows
        named a staff tenant and the roster had no track; portable_staff converts them."""
        drift = PREVIOUS_FORMAT_DRIFT.get(model_label)
        if drift is None or self.format_version() != 1:
            return False
        return expected - actual <= drift[0] and actual - expected <= drift[1]

    def json(self, relative_path):
        path = self.root / relative_path
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ArchiveFormatError(f"Invalid archive JSON: {relative_path}.") from exc

    def json_lines(self, relative_path):
        path = self.root / relative_path
        if not path.is_file():
            raise ArchiveFormatError(f"Archive sidecar is missing: {relative_path}.")
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ArchiveFormatError(
                        f"Invalid JSON line in {relative_path}:{line_number}."
                    ) from exc


def _validated_csv_rows(reader, path):
    for row in reader:
        if None in row or None in row.values():
            raise ArchiveFormatError(
                f"Archive row has the wrong number of columns: {path}:{reader.line_num}."
            )
        yield row


def database_value(field, raw):
    """Coerce one CSV cell without confusing a legal empty string with NULL."""
    if raw == "":
        if field.null:
            return None
        if isinstance(field, (models.CharField, models.TextField)):
            return ""
        if field.has_default():
            return field.get_default()
        raise ArchiveFormatError(
            f"{field.model._meta.label}.{field.name} cannot be empty."
        )
    if isinstance(field, models.JSONField):
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ArchiveFormatError(
                f"Invalid JSON for {field.model._meta.label}.{field.name}."
            ) from exc
    if isinstance(field, models.BooleanField):
        # Decode exactly what the exporter encodes. `data_export/archive.py::csv_value`
        # writes booleans as lowercase "true"/"false", while Django's
        # `BooleanField.to_python` accepts "True"/"1"/"t" and rejects that spelling --
        # so delegating here silently fails on every boolean column in the archive.
        # Both halves of our own format must agree explicitly.
        if raw in ("true", "false"):
            return raw == "true"
        raise ArchiveFormatError(
            f"Invalid boolean for {field.model._meta.label}.{field.name}: {raw!r}."
        )
    try:
        return field.to_python(raw)
    except Exception as exc:
        raise ArchiveFormatError(
            f"Invalid value for {field.model._meta.label}.{field.name}."
        ) from exc
