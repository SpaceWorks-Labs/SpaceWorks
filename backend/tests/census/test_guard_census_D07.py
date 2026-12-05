"""A capability telemetry exception must never hide a domain audit or mutation."""
from types import SimpleNamespace

import pytest

from tests.census.guard_census_D07 import capability_audit

pytestmark = [pytest.mark.area_tenancy]
SQL = ('INSERT INTO "audit_auditlog" ("actor_id", "action", "target_type", "target_id", '
       '"makerspace_id", "meta") VALUES (%s, %s, %s, %s, %s, %s) RETURNING "audit_auditlog"."id"')


@pytest.mark.parametrize("change", ["domain_action", "actor", "tenant", "target", "wrong_route", "second_write", "many"])
def test_refusal_guard_rejects_nontelemetry_audit_or_secondary_mutation(change):
    meta = {"capability": "backup", "path": "admin-makerspace-backups", "actor_kind": "anonymous"}
    params = [None, "rls.capability_used", "", "", None, SimpleNamespace(adapted=meta)]
    sql, many = SQL, False
    if change == "domain_action":
        params[1] = "inventory.updated"
    elif change == "actor":
        params[0] = 1
    elif change == "tenant":
        params[4] = 1
    elif change == "target":
        params[3] = "1"
    elif change == "wrong_route":
        meta["path"] = "admin-backup-download-url"
    elif change == "second_write":
        sql += '; DELETE FROM "inventory_inventoryproduct"'
    else:
        many = True
    assert capability_audit(sql, params, many, "admin-makerspace-backups") is None
