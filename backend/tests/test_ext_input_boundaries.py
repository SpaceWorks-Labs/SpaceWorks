"""Whole-value and post-normalization validation at import, identity and media boundaries."""

from unittest.mock import create_autospec
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.clerk_config import clerk_origin
from apps.accounts.hosted_idp_config import _supabase_base
from apps.accounts.oidc_browser_attempts import _valid_redirect
from apps.accounts.safe_next import validate_next_path
from apps.admin_api import bulk_import_parsers, bulk_import_sheet, import_sources_sheets
from apps.card_designs import data_fields, layout_studio, numbering, verification, views_verify_staff
from apps.card_designs.photo_batch_intake import read_uploads
from apps.card_designs.views_holder_face import data_uri
from apps.events.contributions.errors import ProgrammeError as ImportErrorResponse
from apps.events.hackathons.admission_errors import ProgrammeError as CriteriaError
from apps.events.hackathons.admission_stages import validate_criteria
from apps.events.hackathons.team_workflow import normalized_name
from apps.events.mentoring.import_parser import parse
from apps.events.programme.broadcast_markdown import safe_url
from apps.events.staged_forms import upload_reads
from apps.id_programmes.questions import validate_schema
from apps.makerspaces import membership_consent, membership_number, models_membership_records
from apps.makerspaces.hosting import canonical_host
from apps.makerspaces.models import normalize_frontend_domain
from apps.notifications.legacy_feed_scope import _request_id
from apps.payments.event_payouts import downloads as finance_downloads
from apps.tenant_migration.import_staging import _safe_relative_path
from apps.tenant_migration.insertion_errors import ArchiveFormatError


def test_sheet_gid_requires_a_whole_decoded_value():
    url = "https://docs.google.com/spreadsheets/d/" + "a" * 20 + "/edit"
    assert import_sources_sheets.export_url(url + "?gid=123").endswith("&gid=123")
    for link in (url + "?gid=123%0A", url + "#gid=123%0A"):
        with pytest.raises(import_sources_sheets.SheetImportError) as caught:
            import_sources_sheets.export_url(link)
        assert (caught.value.status_code, caught.value.code) == (400, "sheet_url_invalid")


@pytest.mark.parametrize(("validate", "args", "field"), [
    (layout_studio.text_extras, ({"translations": {"en\n": "Sample"}}, {}), "translations"),
    (numbering.validate, ("AB", "LAB\n{SEQ}"), "pattern"),
    (membership_number.validate_pattern, ("LAB\n{number}",), "member_number_pattern"),
    (validate_schema, ([{"key": "diet\n", "label": "Diet"}],), "form_schema"),
    (membership_consent.validate_purposes, ([{"key": "photo\n", "label": "Photos"}],), "consent_purposes"),
])
def test_nested_and_derived_values_require_a_whole_match(validate, args, field):
    with pytest.raises(ValidationError) as caught:
        validate(*args)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {field: "invalid"})


def test_rejects_a_newline_in_an_admission_criterion_key():
    with pytest.raises(CriteriaError) as caught:
        validate_criteria([{"key": "design\n", "label": "Design"}])
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "invalid_criteria")


@pytest.mark.parametrize(("validate", "value", "message"), [
    (models_membership_records.validate_gstin, "29ABCDE1234F1Z5", "Enter a 15-character GSTIN"),
    (models_membership_records.validate_state_code, "29", "Enter the two-digit state code"),
])
def test_model_record_validators_reject_a_trailing_newline(validate, value, message):
    assert validate(value) is None
    with pytest.raises(DjangoValidationError, match=message):
        validate(value + "\n")


def test_card_tags_and_legacy_machine_scope_paths_are_checked_as_a_whole():
    assert data_fields.valid_tag("field:diet")
    assert not data_fields.valid_tag("field:diet\n")
    path = "/admin/machine-service/requests/42"
    assert _request_id(path) == 42
    assert _request_id(path + "\n") is None


@pytest.mark.parametrize("staff", [False, True])
def test_card_token_with_a_trailing_newline_is_concealed_before_lookup(monkeypatch, staff):
    module = views_verify_staff if staff else verification
    objects = Mock()
    monkeypatch.setattr(module, "CardVerifyToken", SimpleNamespace(objects=objects))
    token = "a" * 43 + "\n"
    with pytest.raises(NotFound) as caught:
        (module._panel(None, token) if staff else module.check(token))
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")
    objects.filter.assert_not_called()


@pytest.mark.parametrize("path", ["/.//example.test", "/a/..//example.test", "/%2e//example.test"])
def test_relative_redirect_checks_dot_segment_normalization(path):
    with pytest.raises(ValidationError) as caught:
        validate_next_path(path)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, ["invalid"])
    assert validate_next_path("/a/../members?tab=open") == "/a/../members?tab=open"


def test_origin_checks_reject_embedded_controls_instead_of_silently_joining_lines():
    assert normalize_frontend_domain(" HTTPS://Auth.Example.Test/account ") == "auth.example.test"
    assert normalize_frontend_domain("https://auth.exa\nmple.test/account") is None
    for read_origin in (clerk_origin, _supabase_base):
        assert read_origin("https://auth.example.com") == "https://auth.example.com"
        assert read_origin("https://auth.exa\nmple.com") is None
    assert _valid_redirect("https://auth.example.test/callback", "https://auth.example.test")
    assert not _valid_redirect("https://auth.exa\nmple.test/callback", "https://auth.example.test")
    assert canonical_host("auth.example.test:443") == "auth.example.test"
    assert canonical_host("auth.example.test:\uff14\uff14\uff13") is None


def test_team_name_fits_the_database_after_casefolding():
    assert normalized_name("Stra\u00dfe") == ("Stra\u00dfe", "strasse")
    with pytest.raises(CriteriaError) as caught:
        normalized_name("\u00df" * 51)
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "invalid_team_name")


def test_broadcast_checks_the_decoded_email_address():
    assert safe_url("mailto:team@example.test") == "mailto:team@example.test"
    assert safe_url("mailto:team%0A@example.test") is None
    assert safe_url("https://example.test/guide%20notes") == "https://example.test/guide%20notes"


def _workbook_with_dtd(part, encoding):
    book = Workbook()
    book.active.append(["team_id", "member_ids", "alias"])
    book.active.append([21, "17;18", "Bench A"])
    original, amended = BytesIO(), BytesIO()
    book.save(original)
    with ZipFile(original) as source, ZipFile(amended, "w") as target:
        for entry in source.infolist():
            contents = source.read(entry)
            if entry.filename == part:
                tag = "worksheet" if part.endswith("sheet1.xml") else "Relationships"
                contents = (f"<!DOCTYPE {tag}>" + contents.decode("utf-8")).encode(encoding)
            target.writestr(entry, contents)
    return amended.getvalue()


@pytest.mark.parametrize(("part", "encoding"), [
    ("xl/worksheets/sheet1.xml", "utf-16"),
    ("xl/_rels/workbook.xml.rels", "utf-8"),
])
def test_xlsx_imports_refuse_document_types_before_loading(part, encoding, monkeypatch):
    data = _workbook_with_dtd(part, encoding)
    importer = Mock(side_effect=AssertionError("workbook reached the importer"))
    monkeypatch.setattr("openpyxl.load_workbook", importer)
    with pytest.raises(ImportErrorResponse) as caught:
        parse(data, filename="teams.xlsx")
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "invalid_import")
    for read, value in (
        (bulk_import_parsers.xlsx_rows, data),
        (bulk_import_sheet.sheet_rows_from_upload, SimpleUploadedFile("teams.xlsx", data)),
    ):
        with pytest.raises(ValueError, match=r"^XLSX file could not be read\.$"):
            read(value)
    importer.assert_not_called()


def test_xlsx_checks_normalized_archive_parts_and_expansion(tmp_path, monkeypatch):
    workbook = tmp_path / "test.xlsx"
    with ZipFile(workbook, "w") as archive:
        archive.writestr("xl/\uff0e\uff0e /sheet.xml", "<sheet/>")
    with pytest.raises(ValueError, match="Unsafe XLSX part name"):
        bulk_import_parsers.preflight_workbook(workbook.read_bytes())
    monkeypatch.setattr(bulk_import_parsers, "MAX_WORKBOOK_EXPANDED_BYTES", 2)
    with pytest.raises(bulk_import_parsers.BulkImportLimitError, match="This archive is too large"):
        bulk_import_parsers.preflight_workbook(workbook.read_bytes())


@pytest.mark.parametrize("filename", ["memo\uff0fworkshop.pdf", "memo\u202eworkshop.pdf"])
def test_private_download_uses_safe_attachment_name_after_normalization(filename, monkeypatch):
    row = SimpleNamespace(pk=1, object_key="final/doc", final_version_id=None, expires_at=None,
                          actual_bytes=3, canonical_mime="application/pdf", original_filename=filename,
                          makerspace=None, makerspace_id=2, purpose="reimbursement_receipt", generation=1)
    request = SimpleNamespace(method="HEAD", headers={}, user=None)
    storage = SimpleNamespace(bucket="private", read_range=Mock(), reader=Mock())
    monkeypatch.setattr("apps.events.staged_forms.storage.storage", lambda: storage)
    monkeypatch.setattr(upload_reads, "authorize", lambda *args, **kwargs: (row, filename))
    response = upload_reads.download(request)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == 'attachment; filename="stage-file-1.pdf"'

    monkeypatch.setattr(finance_downloads, "authorized", lambda *args, **kwargs: (row, False))
    monkeypatch.setattr(finance_downloads, "asset_bucket", lambda _: "private")
    monkeypatch.setattr(finance_downloads, "boundary_tenant_write", lambda _: nullcontext())
    monkeypatch.setattr(finance_downloads, "record", Mock())
    monkeypatch.setattr(finance_downloads, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(finance_downloads, "lock_makerspaces", create_autospec(finance_downloads.lock_makerspaces))
    response = finance_downloads.response(request=request, makerspace_id=2, asset_id=1, storage=storage)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Disposition"] == "attachment; filename=finance-document.pdf"


@pytest.mark.parametrize("name", ["C:report.json", "rows\\report.json", "rows/.. /report.json"])
def test_migration_archive_requires_portable_relative_paths(name):
    assert _safe_relative_path("rows/report.json").as_posix() == "rows/report.json"
    with pytest.raises(ArchiveFormatError, match="The migration archive contains an unsafe path"):
        _safe_relative_path(name)


def test_photo_zip_checks_hidden_names_in_the_normalized_archive():
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("photos/\uff0ehidden.jpg", b"hidden")
        archive.writestr("photos/portrait.jpg", b"photo")
    result = read_uploads([SimpleUploadedFile("photos.zip", buffer.getvalue())])
    assert result.photos == [("portrait.jpg", b"photo")]


def test_card_face_does_not_repackage_arbitrary_xml_as_an_svg_image():
    assert data_uri(b'<?xml version="1.0"?><note/>') is None
    assert data_uri(b'<svg xmlns="http://www.w3.org/2000/svg"/>') is None
    assert data_uri(b"RIFF\x00\x00\x00\x00WAVE") is None
    assert data_uri(b"\x89PNG\r\n\x1a\n").startswith("data:image/png;base64,")
