"""Confirmed product defects only; proof/review gaps cannot acquire xfail marks.

Decision 573 permits strict product-defect xfails. The round-five instruction
requires an execution citation, product file:line and exact fix for every ID.
The execution log is an audit citation, not a dependency of CI checkout paths.
"""
import re

import pytest


PRODUCT_DEFECTS = {
    "CENSUS-D04-2": {
        "location": "apps/forms_schema/profile_fields.py:120",
        "evidence": "census-r4-12.log:5658",
        "fix": "In normalize_dob retain explicit caller today; replace date.today() fallback "
               "with timezone.now().astimezone(ZoneInfo(settings.TIME_ZONE)).date(). "
               "Tenant/event callers must keep supplying their owning local day.",
    },
}


def product_defect_mark(identifier, reason):
    assert re.fullmatch(r"CENSUS-D04-\d+", identifier), identifier
    record = PRODUCT_DEFECTS[identifier]
    assert re.fullmatch(r"apps/.+\.py:\d+", record["location"]), identifier
    # An execution-log citation, or the owner decision (627) that states the rule a source-observed site violates.
    assert re.fullmatch(r"(census-r4-\d+\.log:\d+|decision-627:[a-z0-9_]+)", record["evidence"]), identifier
    assert len(record["fix"].strip()) >= 40, identifier
    return pytest.mark.xfail(strict=True, raises=AssertionError,
                             reason=f"{identifier}: {record['location']}: {reason}; fix: {record['fix']}")
