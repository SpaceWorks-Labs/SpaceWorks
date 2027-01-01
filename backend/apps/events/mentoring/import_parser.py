"""Bounded explicit-ID team mapping; never guess identities from contact strings."""
from django.utils.translation import gettext
import csv
import io
import zipfile
from apps.admin_api.bulk_import_parsers import check_workbook_parts, csv_records
from apps.events.contributions.errors import ProgrammeError

MAX_BYTES = 1_000_000
HEADERS = ("team_id", "member_ids", "alias")


def parse(raw: bytes, *, filename: str):
    if len(raw) > MAX_BYTES:
        raise ProgrammeError("import_too_large", gettext("Keep imports below 1 MB."), status=413)
    try:
        if filename.lower().endswith(".csv"):
            text = raw.decode("utf-8-sig")
            records = list(csv_records(csv.reader(io.StringIO(text), strict=True)))
        elif filename.lower().endswith(".xlsx"):
            # Inspect expansion before a spreadsheet parser allocates XML trees.
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                check_workbook_parts(archive, max_parts=100, max_expanded_bytes=4 * MAX_BYTES, reject_active_parts=True)
            from openpyxl import load_workbook
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
            try:
                if len(workbook.worksheets) != 1:
                    raise ValueError()
                records = []
                for row in workbook.active.iter_rows():
                    if len(records) > 500 or len(row) > 3 or any(cell.data_type == "f" for cell in row):
                        raise ValueError()
                    records.append([cell.value if cell.value is not None else "" for cell in row])
            finally:
                workbook.close()
        else:
            raise ValueError()
        if not records or tuple(records[0]) != HEADERS or len(records) > 501:
            raise ValueError()
        result, seen = [], set()
        for record in records[1:]:
            if len(record) != 3:
                raise ValueError()
            if type(record[0]) not in (str, int):
                raise ValueError()
            team_id = int(record[0])
            members = [int(x.strip()) for x in str(record[1]).split(";")]
            alias = str(record[2]).strip()
            if team_id < 1 or team_id in seen or not members or len(members) > 50 or min(members) < 1 or len(set(members)) != len(members):
                raise ValueError()
            if not alias or len(alias) > 100 or any(ord(c) < 32 for c in alias):
                raise ValueError()
            seen.add(team_id)
            result.append({"team_id": team_id, "member_ids": members, "alias": alias})
        return result
    except (ValueError, TypeError, UnicodeError, csv.Error, zipfile.BadZipFile, KeyError, OSError, RuntimeError) as exc:
        raise ProgrammeError("invalid_import", gettext("Use one sheet with team_id, member_ids (semicolon-separated IDs), and alias; no formulas."), status=400) from exc
