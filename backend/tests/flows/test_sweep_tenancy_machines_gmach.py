"""GAP-MACH2 tenancy sweep: machine-side STAFF routes (machines + admin_api machine slice), foreign id vs missing id."""
import pytest

from tests.flows.sweep_tenancy_support_gmach import prove_tenancy
from tests.flows.sweep_tenancy_world_gmach import worlds

pytestmark = pytest.mark.django_db
M, J, S = {"pk": "foreign:machine"}, {"pk": "foreign:job"}, {"pk": "foreign:session"}
MS = {"makerspace_id": "foreign_makerspace"}
HOME = "home_makerspace"
# (route name, METHOD, spec {url param: token}, body)
CASES = [
    ("admin-machine-consumables", "POST", M, {"measurement": "count", "label": "x"}),
    ("admin-machine-consumable-detail", "DELETE", {**M, "cid": "foreign:consumable"}, None),
    ("admin-machine-consumption-log", "POST", {**M, "cid": "foreign:consumable"}, {"delta": "1"}),
    ("admin-machine-document-detail", "DELETE", {"pk": "foreign:document"}, None),
    ("admin-machine-document-presign", "POST", M, {"doc_type": "manual", "filename": "a.pdf", "content_type": "application/pdf"}),
    ("admin-machine-documents", "POST", M, {}),
    ("admin-machine-downtime", "PATCH", M, {}),
    ("admin-machine-error-logs", "POST", M, {"message": "m"}),
    ("admin-machine-image", "DELETE", M, None),
    ("admin-machine-image", "POST", M, {}),
    ("admin-machine-image", "PUT", M, {}),
    ("admin-machine-open-access", "PATCH", M, {"open_to_all_members": True}),
    ("admin-machine-operator-detail", "DELETE", {**M, "user_pk": "foreign:operator_user"}, None),
    ("admin-machine-operator-detail", "PATCH", {**M, "user_pk": "foreign:operator_user"}, {"access_level": "manage"}),
    ("admin-machine-publicity", "PATCH", M, {"is_public": True}),
    ("admin-machine-set-status", "POST", M, {"status": "idle"}),
    ("admin-machine-unretire", "POST", M, {}),
    ("admin-machine-usage", "POST", M, {}),
    ("admin-machine-tagout", "POST", M, {"reason": "r"}),
    ("admin-machine-retire", "POST", M, {}),
    ("admin-machine-tagout-release", "POST", M, {}),
    ("admin-machine-job-assign", "POST", J, {}),
    ("admin-machine-job-queue-now", "POST", J, {}),
    ("admin-machine-job-quote", "POST", J, {}),
    ("admin-machine-job-reorder", "POST", J, {}),
    ("admin-machine-job-request-changes", "POST", J, {"note": "n"}),
    ("admin-machine-job-uncollected", "POST", J, {}),
    ("admin-machine-job-urgent", "POST", J, {}),
    ("admin-machine-service-request-accept", "POST", J, {}),
    ("admin-machine-service-request-cancel", "POST", J, {}),
    ("admin-machine-service-request-collect", "POST", J, {}),
    ("admin-machine-service-request-complete", "POST", J, {}),
    ("admin-machine-service-request-fail", "POST", J, {}),
    ("admin-machine-service-request-reject", "POST", J, {"reason": "r"}),
    ("admin-machine-service-request-reprint", "POST", J, {}),
    ("admin-machine-service-request-start", "POST", J, {}),
    ("admin-machine-service-file-finalize", "POST", J, {}),
    ("admin-machine-service-file-presign", "POST", J, {}),
    ("admin-machine-service-file-detail", "DELETE", {"pk": "foreign:file"}, None),
    ("admin-machine-job-batch-complete", "POST", {"pk": "foreign:batch"}, {}),
    ("admin-machine-session-amend", "POST", S, {}),
    ("admin-machine-session-assign", "POST", S, {}),
    ("admin-machine-session-confirm", "POST", S, {}),
    ("admin-machine-session-stop", "POST", S, {}),
    ("admin-machine-service-printer-pool-adjustments", "POST", {"pk": "foreign:pool"}, {"delta_grams": "1", "reason": "r"}),
    ("admin-machine-service-printer-pool-detail", "PATCH", {"pk": "foreign:pool"}, {"material": "PETG"}),
    ("admin-machine-job-consumables", "POST", {"makerspace_id": HOME, "pk": "foreign:job"}, {}),
    ("admin-machine-type-job-settings", "PUT", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("admin-machine-type-session-settings", "PUT", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("admin-machine-type-pricing-detail", "PUT", {"makerspace_id": HOME, "machine_type_id": "foreign:mtype"}, {}),
    ("machine-material-detail", "PATCH", {"makerspace_id": HOME, "pk": "foreign:material"}, {"name": "n"}),
    ("machine-material-detail", "DELETE", {"makerspace_id": HOME, "pk": "foreign:material"}, None),
    ("machine-type-consumable-detail", "PATCH", {"makerspace_id": HOME, "type_id": "foreign:mtype", "pk": "foreign:tconsumable"}, {"name": "n"}),
    ("machine-type-consumable-detail", "DELETE", {"makerspace_id": HOME, "type_id": "foreign:mtype", "pk": "foreign:tconsumable"}, None),
    ("machine-type-consumables", "POST", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("machine-type-document-detail", "DELETE", {"makerspace_id": HOME, "type_id": "foreign:mtype", "pk": "foreign:tdoc"}, None),
    ("machine-type-document-presign", "POST", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("machine-type-documents", "POST", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("machine-type-setup", "PATCH", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("machine-type-booking-defaults-apply", "POST", {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {}),
    ("machine-type-templates", "POST", MS, {}),
    ("admin-machines", "POST", MS, {"name": "n"}),
    ("admin-machine-types", "POST", MS, {"name": "n"}),
    ("admin-machine-access", "POST", MS, {}),
    ("admin-machine-job-batch-start", "POST", MS, {}),
    ("admin-machine-sessions", "POST", MS, {}),
    ("admin-machine-service-printer-pools", "POST", MS, {}),
    ("admin-machine-service-printer-typed-manual-usage", "POST", MS, {}),
    ("admin-machine-service-request-list-create", "POST", MS, {}),
]


@pytest.fixture
def sweep():
    return worlds()


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_machine_route(case, sweep):
    _home, _foreign, tokens, client = sweep
    name, method, spec, body = case
    prove_tenancy(client, name, method, spec, tokens, body)
