import csv
import io
import json
import zipfile
from codecs import BOM_UTF8
from datetime import date, datetime, time
from unicodedata import normalize
from xml.parsers import expat

from django.utils.translation import gettext

MAX_IMPORT_ROWS = 5000
MAX_IMPORT_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_WORKBOOK_PARTS = 1000
MAX_WORKBOOK_EXPANDED_BYTES = 100 * 1024 * 1024


class BulkImportLimitError(ValueError):
    pass


class InvalidImportEncoding(ValueError):
    pass


class InvalidDelimitedFile(ValueError):
    pass


# csv's own default, checked here too: its limit is process-wide and reading a portable archive raises it.
CELL_MAX_CHARS = 131072


def _too_long(record):
    cells = record.values() if isinstance(record, dict) else record
    return any(_too_long(cell) if isinstance(cell, list) else len(cell or "") > CELL_MAX_CHARS for cell in cells)


def csv_records(reader):
    refusal = gettext("A cell in this file is too long or malformed.")
    try:
        header = getattr(reader, "fieldnames", None)
        if header and _too_long(header):
            raise InvalidDelimitedFile(refusal)
        for record in reader:
            if _too_long(record):
                raise InvalidDelimitedFile(refusal)
            yield record
    except csv.Error:
        raise InvalidDelimitedFile(refusal) from None


def rows_from_upload(uploaded_file):
    name = uploaded_file.name.lower()
    size = getattr(uploaded_file, "size", None)
    if size is not None and size > MAX_IMPORT_UPLOAD_BYTES:
        raise ValueError(
            f"Import file must be {MAX_IMPORT_UPLOAD_BYTES} bytes or smaller."
        )
    data = uploaded_file.read()
    if name.endswith(".json"):
        try:
            parsed = json.loads(data.decode("utf-8-sig"))
        except UnicodeDecodeError:
            raise InvalidImportEncoding(gettext("Save the JSON file as UTF-8 and try again.")) from None
        if not isinstance(parsed, list) or any(not isinstance(row, dict) for row in parsed):
            raise ValueError("JSON import must be a list of row objects.")
        validate_row_count(parsed)
        return parsed
    if name.endswith(".tsv"):
        return delimited_rows(data, "\t")
    if name.endswith(".xlsx"):
        return xlsx_rows(data)
    return delimited_rows(data, None)


def sniff_delimiter(text):
    """`,` `;` or tab from the header line (German Excel saves CSV with `;`); comma when unsure."""
    header = text.split("\n", 1)[0]
    try:
        return csv.Sniffer().sniff(header, delimiters=",;\t").delimiter
    except csv.Error:
        return ","


def delimited_rows(data, delimiter):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.removeprefix(BOM_UTF8).decode("cp1252")
        except UnicodeDecodeError:
            raise InvalidImportEncoding(gettext("Save the file as CSV UTF-8 and try again.")) from None
    rows = []
    delimiter = delimiter or sniff_delimiter(text)
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    for row in csv_records(reader):
        if is_blank_row(row):
            continue
        rows.append(row)
        if len(rows) > MAX_IMPORT_ROWS:
            raise BulkImportLimitError(
                f"Bulk import is limited to {MAX_IMPORT_ROWS} rows."
            )
    return rows


class _XmlRootReached(Exception):
    pass


def _root_started(*args):
    raise _XmlRootReached


def _reject_doctype(*args):
    raise ValueError("XLSX XML document types are not accepted.")


def check_workbook_parts(archive, *, max_parts, max_expanded_bytes, reject_active_parts=False):
    """Check OPC parts before openpyxl opens any XML, including relationships and UTF-16."""
    entries = archive.infolist()
    if len(entries) > max_parts or sum(entry.file_size for entry in entries) > max_expanded_bytes:
        raise BulkImportLimitError(gettext("This archive is too large."))
    for entry in entries:
        raw_name = entry.orig_filename
        name = normalize("NFKC", raw_name)
        if (any(not char.isprintable() or char in "\\:" for char in raw_name + name)
                or any(not part.strip(" .") for part in name.rstrip("/").split("/"))
                or entry.flag_bits & 1):
            raise ValueError("Unsafe XLSX part name or encryption.")
        if reject_active_parts and any(part in name.lower() for part in ("vbaproject", "externallinks/")):
            raise ValueError("Active XLSX parts are not accepted.")
        if entry.is_dir():
            continue
        parser = expat.ParserCreate()
        parser.StartDoctypeDeclHandler = _reject_doctype
        parser.StartElementHandler = _root_started
        try:
            # A relationship can point to XML with an unusual suffix. Inspect every part's prolog.
            with archive.open(entry) as source:
                while chunk := source.read(8192):
                    parser.Parse(chunk, False)
                parser.Parse(b"", True)
        except _XmlRootReached:
            continue
        except expat.ExpatError as exc:
            if name.lower().endswith((".xml", ".rels")):
                raise ValueError("Invalid XLSX XML part.") from exc


def preflight_workbook(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        check_workbook_parts(archive, max_parts=MAX_WORKBOOK_PARTS, max_expanded_bytes=MAX_WORKBOOK_EXPANDED_BYTES)


def xlsx_rows(data):
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("XLSX import requires openpyxl to be installed.") from exc
    try:
        preflight_workbook(data)
        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            return _xlsx_rows(workbook)
        finally:
            workbook.close()
    except BulkImportLimitError:
        raise
    except Exception as exc:
        raise ValueError("XLSX file could not be read.") from exc


def _xlsx_rows(workbook):
    # The first sheet in tab order, never `workbook.active`: the column-matching
    # preview (bulk_import_sheet.py) reads this one, and the import must agree.
    if not workbook.worksheets:
        return []
    sheet = workbook.worksheets[0]
    rows = sheet.iter_rows(values_only=True)
    header_row = next(rows, None)
    if not header_row:
        return []
    headers = [str(value or "").strip() for value in header_row]
    parsed_rows = []
    for row in rows:
        parsed = {
            headers[index]: _typed(value)
            for index, value in enumerate(row)
            if index < len(headers)
        }
        if is_blank_row(parsed):
            continue
        parsed_rows.append(parsed)
        if len(parsed_rows) > MAX_IMPORT_ROWS:
            raise BulkImportLimitError(
                f"Bulk import is limited to {MAX_IMPORT_ROWS} rows."
            )
    return parsed_rows


def _typed(value):
    """A date or number cell as the text the same CSV would hold: every importer reads text."""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time.min else value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)  # a phone or member number Excel kept as 9.87E9, not "9870000000.0"
    return value


def validate_row_count(rows):
    if len(rows) > MAX_IMPORT_ROWS:
        raise BulkImportLimitError(f"Bulk import is limited to {MAX_IMPORT_ROWS} rows.")


def is_blank_row(row):
    return all(str(value or "").strip() == "" for value in row.values())

