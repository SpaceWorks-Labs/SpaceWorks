import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from inspect import signature
import socket
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from apps.admin_api.bulk_import_members import normalise
from apps.admin_api.bulk_import_parsers import InvalidDelimitedFile, delimited_rows
from apps.admin_api.import_sources_sheets import SheetImportError, fetch_sheet
from apps.analytics import grafana_client
from apps.data_export.archive import configure_portable_csv_reader
from apps.operations import reports_tax_gst, reports_tax_gst_json
from apps.operations.report_definitions_existing import EXISTING_REPORT_DEFINITIONS
from apps.operations.report_member_scope import SCOPED_MEMBER_REPORT_KEYS
from apps.operations.report_registry import REPORT_REGISTRY
from apps.operations.reports_machine_sessions import open_hours
from apps.operations import reports_shop, reports_tax_returns, schedule_loans

UTC = timezone.utc
SHEET_URL = "https://docs.google.com/spreadsheets/d/test_sheet_123456789012345/export?format=csv"
PUBLIC_IP = "8.8.8.8"


def public_answers(port):
    return [
        (socket.AF_INET6, socket.SOCK_STREAM, 0, "", ("2001:4860:4860::8888", port, 0, 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", (PUBLIC_IP, port)),
    ]


class ReportRegressions(SimpleTestCase):
    def test_member_row_report_keys_are_scoped_and_win_back_is_unschedulable(self):
        member_lists = {
            key for key, definition in REPORT_REGISTRY.items()
            if definition.builder_path.startswith("apps.operations.reports_membership_l4_lists.")
        }
        self.assertEqual(member_lists, {
            "member-register", "membership-win-back", "membership-breakdown",
            "membership-expiry-calendar", "membership-applications-funnel",
        })
        self.assertLessEqual(member_lists, SCOPED_MEMBER_REPORT_KEYS)
        self.assertFalse(REPORT_REGISTRY["membership-win-back"].schedulable)

    def test_machine_builders_have_one_scoped_definition(self):
        keys = {"machine-usage", "maintenance-activity"}
        self.assertFalse(keys & {definition.key for definition in EXISTING_REPORT_DEFINITIONS})
        for key in keys:
            self.assertIn("actor", signature(REPORT_REGISTRY[key].builder()).parameters)

    def test_open_hours_include_every_split_shift(self):
        intervals = [{"start": "08:00", "end": "10:00"}, {"start": "14:00", "end": "16:00"}]
        space = SimpleNamespace(timezone="UTC", opening_hours={
            "weekly": dict.fromkeys(("mon", "tue", "wed", "thu", "fri"), intervals),
        })
        start = datetime(2026, 1, 5, tzinfo=UTC)
        self.assertEqual(open_hours(space, start, start + timedelta(weeks=43)), Decimal(860))

    def test_export_credit_note_is_a_signed_table_row_and_a_json_note(self):
        space = SimpleNamespace(timezone="UTC")
        when = datetime(2026, 1, 5, tzinfo=UTC)

        def document(number, kind, amount):
            return SimpleNamespace(number=number, number_series=kind, sequence=1, fy_start=None, kind=kind,
                                   issued_at=when, tax_breakdown={"supply_type": "export_lut",
                                   "figures": {"taxable": amount, "gross": amount}})

        documents = [document("INV-1", "receipt", "1000.00"), document("CN-1", "credit_note", "100.00")]
        with patch.object(reports_tax_gst, "gst_documents", return_value=documents):
            tables = reports_tax_gst.gstr1_tables(space, (None, None))
        self.assertEqual([row["document"] for row in tables["exp"]], ["INV-1"])
        self.assertEqual([row["value"] for row in tables["cdnur"]], [Decimal("-100.00")])
        self.assertEqual(tables["hsn"][0]["value"], Decimal("900.00"))
        draft = reports_tax_gst_json.gstr1_json("29ABCDE1234K1Z0", "012026", tables)
        self.assertEqual([row["val"] for row in draft["exp"][0]["inv"]], [1000.0])
        note, = draft["cdnur"]
        self.assertEqual((note["nt_num"], note["ntty"], note["typ"], note["val"]),
                         ("CN-1", "C", "EXPWOP", 100.0))

    def test_sales_refunds_and_tax_documents_push_windows_into_sql(self):
        from apps.makerspaces.models import Makerspace

        space = Makerspace(id=1, timezone="UTC")
        start = datetime(2026, 1, 1, tzinfo=UTC)
        bounds = (start, start + timedelta(days=31))
        queries = (
            reports_shop.paid_orders(space, bounds),
            reports_shop.shop_refunds(space, bounds),
            reports_tax_returns._documents(space, bounds),
        )
        for rows, timestamp in zip(queries, ("paid_at", "COALESCE", "issued_at")):
            sql, params = rows.query.sql_with_params()
            self.assertIn(timestamp, sql)
            self.assertIn(">=", sql)
            self.assertIn("<", sql)
            self.assertTrue(all(day in params for day in bounds))

    def test_schedule_loan_fallback_uses_the_translation_catalogue(self):
        request = SimpleNamespace(pk=31, items=SimpleNamespace(all=lambda: []))
        with patch.object(schedule_loans, "gettext", return_value="Prêt n°{id}") as translate:
            self.assertEqual(schedule_loans._label(request), ("Prêt n°31", ""))
        translate.assert_called_once_with("Loan #{id}")

    def test_term_chip_queries_compile_without_loading_term_rows(self):
        from apps.admin_api.member_register_filters import TERM_CHIPS, term_chip_member_ids
        from apps.makerspaces.models import Makerspace, MakerspaceMembership

        space = Makerspace(id=1, timezone="UTC", enabled_features=[])
        now = datetime(2026, 1, 1, tzinfo=UTC)
        with patch("apps.makerspaces.platform.feature_enabled", return_value=False):
            for chip in TERM_CHIPS:
                with self.subTest(chip=chip):
                    ids = term_chip_member_ids(space, chip, now)
                    sql, _ = MakerspaceMembership.objects.filter(pk__in=ids).query.sql_with_params()
                    self.assertIn("SELECT", sql)
                    self.assertIn("ORDER BY", sql)
                    self.assertIn("LIMIT 1", sql)

    def test_analytics_masks_member_ids_without_changing_the_column_type(self):
        from apps.analytics.catalogue.registry import all_views

        keys = {"event_orders", "machine_access_grants", "adapter_access_decisions"}
        id_columns = {
            view.name: (column.pii, column.pii_type)
            for view in all_views() if view.name in keys
            for column in view.columns if column.name == "member_id"
        }
        self.assertEqual(id_columns, dict.fromkeys(keys, (True, "bigint")))


class ImportAndTransportRegressions(SimpleTestCase):
    def setUp(self):
        # An archive read earlier in the same process leaves csv's process-wide limit raised.
        self.addCleanup(csv.field_size_limit, csv.field_size_limit())
        configure_portable_csv_reader()

    def test_oversized_and_malformed_upload_cells_return_validation_errors(self):
        for content in (b"name\n" + b"x" * 200_000, b'name\n"unterminated'):
            with self.subTest(size=len(content)), self.assertRaises(InvalidDelimitedFile) as error:
                delimited_rows(content, ",")
            self.assertEqual(str(error.exception), "A cell in this file is too long or malformed.")

    def test_oversized_sheet_cell_has_a_typed_error(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"name\n" + b"x" * 200_000))
        with patch("apps.admin_api.import_sources_sheets._getaddrinfo", return_value=public_answers(443)):
            with self.assertRaises(SheetImportError) as error:
                fetch_sheet(SHEET_URL, max_rows=10, max_bytes=500_000, transport=transport)
        self.assertEqual(error.exception.code, "sheet_too_large")

    def test_sheet_prefers_ipv4_and_preserves_tls_hostname(self):
        def serve(request):
            self.assertEqual(request.url.host, PUBLIC_IP)
            self.assertEqual(request.headers["host"], "docs.google.com")
            self.assertEqual(request.extensions["sni_hostname"], "docs.google.com")
            return httpx.Response(200, content=b"name\nArduino\n")

        with patch("apps.admin_api.import_sources_sheets._getaddrinfo", return_value=public_answers(443)):
            result = fetch_sheet(SHEET_URL, max_rows=10, max_bytes=500, transport=httpx.MockTransport(serve))
        self.assertEqual(result.content, b"name\nArduino\n")

    def test_sheet_uses_validated_ipv6_when_ipv4_cannot_connect(self):
        called = []

        def serve(request):
            called.append(request.url.host)
            if request.url.host == PUBLIC_IP:
                raise httpx.ConnectError("No route", request=request)
            self.assertEqual(request.extensions["sni_hostname"], "docs.google.com")
            return httpx.Response(200, content=b"name\nArduino\n")

        with patch("apps.admin_api.import_sources_sheets._getaddrinfo", return_value=public_answers(443)):
            fetch_sheet(SHEET_URL, max_rows=10, max_bytes=500, transport=httpx.MockTransport(serve))
        self.assertEqual(called, [PUBLIC_IP, "2001:4860:4860::8888"])

    def test_grafana_connects_to_validated_address_with_original_host_and_sni(self):
        client_factory = httpx.Client

        def serve(request):
            self.assertEqual(str(request.url), f"https://{PUBLIC_IP}:3000/grafana/api/health")
            self.assertEqual(request.headers["host"], "grafana.example.org:3000")
            self.assertEqual(request.extensions["sni_hostname"], "grafana.example.org")
            return httpx.Response(200, content=b"healthy")

        with patch.object(grafana_client, "_getaddrinfo", return_value=public_answers(3000)) as resolver:
            with patch.object(httpx, "Client", side_effect=lambda **kw: client_factory(
                transport=httpx.MockTransport(serve), **kw,
            )):
                result = grafana_client.fetch("https://grafana.example.org:3000/grafana",
                                              "/api/health", allow_private=False)
        resolver.assert_called_once_with("grafana.example.org", 3000)
        self.assertEqual(result, (200, "", b"healthy"))

    def test_member_import_resolves_state_names_and_rejects_overlong_gstin(self):
        mapping = {"email": "Email", "state_code": "State", "gstin": "GSTIN"}
        row = {"Email": "member@example.org", "State": "Karnataka", "GSTIN": "29ABCDE1234K1Z0EXTRA"}
        result, errors = normalise(row, mapping)
        self.assertEqual(result["state_code"], "29")
        self.assertEqual(errors, ["gstin_invalid"])
        row.update(State="Unknown", GSTIN="")
        self.assertEqual(normalise(row, mapping)[1], ["state_code_invalid"])
