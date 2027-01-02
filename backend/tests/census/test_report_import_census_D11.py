"""Keep the round-3 product import defect distinct from missing census cases."""
from importlib import import_module
from pathlib import Path
import traceback

import pytest

pytestmark = [pytest.mark.area_audit, pytest.mark.area_reports]


class ReportStorageImportDefect(AssertionError):
    """Only the source-confirmed botocore import error can satisfy this pin."""


# CENSUS-D11-5 fixed (decision 618): report_delivery_storage now imports ResponseParserError from botocore.parsers.
def test_report_storage_imports_the_real_parser_exception_without_a_compatibility_shim():
    from botocore.parsers import ResponseParserError
    try:
        storage = import_module("apps.operations.report_delivery_storage")
    except ImportError as error:
        frames = traceback.extract_tb(error.__traceback__)
        expected = Path("apps/operations/report_delivery_storage.py").parts
        if (error.name == "botocore.exceptions"
                and str(error).startswith("cannot import name 'ResponseParserError' from 'botocore.exceptions'")
                and any(Path(frame.filename).parts[-3:] == expected for frame in frames)):
            raise ReportStorageImportDefect(str(error)) from error
        raise
    assert storage.ResponseParserError is ResponseParserError
