"""An exemption names a live route; a stale or misspelt one would excuse nothing and hide that it does not."""

from tests.write_admission_census.catalog import api_mutations
from tests.write_admission_census.exclusions import EXCLUSIONS
from tests.write_admission_census.body_overrides import ANY_HOST, BODY_OVERRIDES
from tests.write_admission_census.exempt import (
    CLOSING_RECEIPTS, EVIDENCE_CLAIMS, NO_WRITE, REFUSING_WRITERS, RETIRED_ROUTES,
)
from tests.write_admission_census.race import writes_only


def test_exempt_routes_are_mounted_and_not_excluded_as_well():
    names = {(facts["name"] or "").rpartition(":")[2] for facts in api_mutations().values()}
    missing = sorted(set(NO_WRITE) - names)
    assert not missing, missing
    assert not set(RETIRED_ROUTES) - names
    assert not {name for name, _method in EXCLUSIONS} & set(NO_WRITE)


def test_overrides_and_refusing_writers_name_live_routes():
    keys = {((facts["name"] or "").rpartition(":")[2], method) for (_key, method), facts in api_mutations().items()}
    missing = sorted((BODY_OVERRIDES.keys() | ANY_HOST) - keys)
    assert not missing, missing
    assert REFUSING_WRITERS <= {name for name, _method in keys}


def test_kept_writes_name_live_routes_and_one_table_only():
    names = {(facts["name"] or "").rpartition(":")[2] for facts in api_mutations().values()}
    assert not (EVIDENCE_CLAIMS | CLOSING_RECEIPTS.keys()) - names
    assert writes_only('INSERT INTO "audit_auditlog" ("id") VALUES (1)', "audit_auditlog")
    assert not writes_only('INSERT INTO "audit_auditlog_archive" ("id") VALUES (1)', "audit_auditlog")
    assert not writes_only('UPDATE "makerspaces_makerspace" SET "name" = 1', "audit_auditlog")
    assert not writes_only('INSERT INTO "audit_auditlog" ("id") VALUES (1)', None)
