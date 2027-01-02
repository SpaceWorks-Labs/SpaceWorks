"""GAP-MACH2 tenancy sweep: maintenance, warranty, presence and space_controls STAFF routes, foreign id vs missing id."""
import pytest

from tests.flows.sweep_tenancy_support_gmach import prove_tenancy
from tests.flows.sweep_tenancy_world_gmach import worlds

pytestmark = pytest.mark.django_db
HOME, FM = "home_makerspace", "foreign_makerspace"
PK = lambda kind: {"pk": f"foreign:{kind}"}  # noqa: E731
PLAYER = {"makerspace_id": HOME, "pk": "foreign:player"}
SCREEN = {"makerspace_id": HOME, "pk": "foreign:screen"}
ACTOR_GATED = (404, "not_found")  # platform routes: the space is concealed from a non-superadmin, foreign or missing alike
# (route name, METHOD, spec {url param: token}, body, expect refusal, control)
CASES = [
    ("admin-incident-action-detail", "PATCH", PK("incident_action"), {"done": True}),
    ("admin-issue-unassign", "POST", PK("issue"), {}),
    ("admin-issue-work-log", "POST", PK("issue"), {"note": "n", "minutes": 5}),
    ("admin-maintenance-log-document-detail", "DELETE", PK("logdoc"), None),
    ("admin-maintenance-log-document-finalize", "POST", PK("log"), {}),
    ("admin-maintenance-log-document-presign", "POST", PK("log"), {"filename": "a.pdf", "content_type": "application/pdf"}),
    ("admin-maintenance-log-list-create", "POST", {"makerspace_id": HOME, "machine_id": "foreign:machine"}, {"summary": "s"}),
    ("admin-maintenance-schedule-deactivate", "POST", PK("schedule"), {}),
    ("admin-machine-maintenance-run", "POST", PK("schedule"), {}),
    ("admin-technician-consent", "POST", PK("tech"), {}),
    ("admin-technician-detail", "DELETE", PK("tech"), None),
    ("admin-technician-detail", "PATCH", PK("tech"), {"name": "n"}),
    ("admin-technician-opt-in-link", "POST", PK("tech"), {}),
    ("admin-technicians", "POST", {"makerspace_id": FM}, {"name": "n", "kind": "external"}),
    ("admin-technician-defaults", "POST", {"makerspace_id": FM}, {}),
    ("admin-subject-maintenance", "POST", {"makerspace_id": FM}, {}),
    ("admin-work-orders", "POST", {"makerspace_id": FM}, {"title": "t"}),
    ("maintenance-feed", "POST", {"makerspace_id": FM}, {}),
    ("admin-issue-photo-upload", "POST", {"makerspace_id": FM}, {}),
    ("admin-warranty-documents", "POST", PK("warranty"), {}),
    ("admin-work-order-status", "POST", PK("order"), {"status": "in_progress"}),
    ("admin-warranty-document-detail", "DELETE", PK("warranty_doc"), None),
    ("admin-anthias-player", "DELETE", PLAYER, None),
    ("admin-anthias-player", "PATCH", PLAYER, {"name": "n"}),
    ("admin-anthias-player-sync", "POST", PLAYER, {}),
    ("admin-anthias-player-test", "POST", PLAYER, {}),
    ("admin-anthias-players", "POST", {"makerspace_id": FM}, {"name": "n", "host_url": "http://192.168.1.21"}),
    ("admin-presence-display-detail", "DELETE", SCREEN, None),
    ("admin-presence-display-detail", "PATCH", SCREEN, {"name": "n"}),
    ("admin-presence-display-link", "POST", {"makerspace_id": FM}, {}),
    ("admin-presence-display-players", "PUT", SCREEN, {"player_ids": []}),
    ("admin-presence-display-rotate", "POST", SCREEN, {}),
    ("admin-presence-displays", "POST", {"makerspace_id": FM}, {}),
    ("admin-presence-end", "POST", {"makerspace_id": FM}, {}),
    ("admin-presence-now-config", "PUT", {"makerspace_id": FM}, {}),
    ("admin-presence-privacy", "PATCH", {"makerspace_id": FM}, {}),
    ("admin-presence-start", "POST", {"makerspace_id": FM}, {}),
]
PLATFORM = [(f"admin-space-{op}", "POST", {"makerspace_id": FM}, {}, ACTOR_GATED, False)
            for op in ("archive", "purge", "read-only", "read-only-lift", "schedule", "schedule-cancel", "suspend",
                       "transfer-ownership", "unarchive", "unsuspend")]


@pytest.fixture
def sweep():
    return worlds()


@pytest.mark.parametrize("case", CASES + PLATFORM, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_every_upkeep_route(case, sweep):
    _home, _foreign, tokens, client = sweep
    name, method, spec, body, *rest = case
    prove_tenancy(client, name, method, spec, tokens, body, *(rest or []))
