import csv
import json
from datetime import datetime
from io import BytesIO, StringIO
from zoneinfo import ZoneInfo

from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse, StreamingHttpResponse
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class StreamingCsvResponse(StreamingHttpResponse):
    """A streamed CSV that still answers `.content` for callers that read the whole body.

    Django's streaming response deliberately has no `content`; the test client and any
    caller that wants the bytes get them here by materialising the stream once.
    """

    @property
    def content(self):
        # The generator is one-shot; cache so a second read sees the same bytes.
        if not hasattr(self, "_materialized_content"):
            self._materialized_content = b"".join(self.streaming_content)
        return self._materialized_content


def _csv_lines(rows, provenance):
    buffer = StringIO()
    writer = csv.writer(buffer)
    # Written raw, not through the writer: the JSON filters contain commas and the whole
    # point of the line is to stay readable as one `# key=value ...` comment.
    yield provenance.header_line() + "\r\n"
    for row in rows:
        writer.writerow([_export_cell(value) for value in row])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate(0)


def _csv_response(rows, filename, *, provenance):
    response = StreamingCsvResponse(_csv_lines(rows, provenance), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def csv_bytes(rows, *, provenance):
    return "".join(_csv_lines(rows, provenance)).encode("utf-8")


def write_xlsx(output, rows, *, provenance):
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Report")
    zone = ZoneInfo(provenance.timezone)
    for row in rows:
        sheet.append([_xlsx_cell(value, zone) for value in row])
    provenance_sheet = workbook.create_sheet("Provenance")
    for key, value in (*provenance.items(), ("timezone", zone.key)):
        provenance_sheet.append([key, _xlsx_cell(value, zone)])
    workbook.save(output)


def xlsx_bytes(rows, *, provenance):
    buffer = BytesIO()
    write_xlsx(buffer, rows, provenance=provenance)
    return buffer.getvalue()


def _xlsx_response(rows, filename, *, provenance):
    response = HttpResponse(xlsx_bytes(rows, provenance=provenance), content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _xlsx_cell(value, zone):
    if isinstance(value, datetime) and value.utcoffset() is not None:
        return value.astimezone(zone).replace(tzinfo=None)
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    return _export_cell(value)


def _export_cell(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, cls=DjangoJSONEncoder, ensure_ascii=False, sort_keys=True)
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{value}"
    return value
