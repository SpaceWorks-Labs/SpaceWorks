"""Executed r2 defect provenance; enrollment still comes from the live resolver."""
import json
from functools import lru_cache
from pathlib import Path

import pytest

from tests.census.assertions_census_D07 import AuthenticationConcealmentDefect, NativeConcealmentDefect


@lru_cache(maxsize=1)
def results():
    return json.loads(Path(__file__).with_name("round3_results_census_D07.json").read_text(encoding="utf-8"))


def defect_marks(case, *, objects=False):
    browser = "browser_object_403" if objects else "browser_tenant_403"
    native = "native_object_details" if objects else "native_tenant_details"
    return []
