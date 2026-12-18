"""EVT-GAP-CD: edit-flow evidence for the space-keyed card routes (`/api/v1/admin/makerspaces/<id>/...`).

Role families + tenancy: inventory manager (staff, no card action) 403, plain member 404, anonymous 401, and a manager
of another space gets the same 404 for this space as for a missing space id."""
import pytest

from apps.audit.models import AuditLog
from tests.card_designs.flow_cd_world import assert_role_families, build, pair, send

pytestmark = pytest.mark.django_db

SPACE_ROUTES = [
    ("admin-card-approval-levels", "put", {"group": "membership", "required": True}, {}),
    ("admin-card-templates", "post", {}, {}), ("admin-card-template-import", "post", {}, {}),
    ("admin-card-number-schemes", "put", {"prefix": "MEM", "pattern": "{PREFIX}-{SEQ:4}"}, {}),
    ("admin-card-number-scheme-title", "put", {"prefix": "TTL", "pattern": "{PREFIX}-{SEQ:4}"}, {"title_id": 1}),
    ("admin-staff-card-settings", "put", {"prefix": "TEAM", "pattern": "{PREFIX}-{SEQ:4}"}, {}),
    ("admin-staff-card-jobs", "post", {"kind": "bulk_sheet"}, {}), ("admin-staff-card-job-preview", "post", {}, {}),
    ("admin-member-card-jobs", "post", {"kind": "bulk_sheet"}, {}), ("admin-member-card-job-preview", "post", {}, {}),
    ("admin-makerspace-card-brand-kit", "put", {}, {}),
]


@pytest.mark.parametrize("name,method,body,extra", SPACE_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in SPACE_ROUTES])
def test_space_routes_role_families_and_tenancy(name, method, body, extra):
    w = build("cds-roles")
    assert_role_families(w, name, {"makerspace_id": w.space.pk, **extra}, body=body, method=method,
                         absent_key="makerspace_id")
    assert not AuditLog.objects.filter(makerspace=w.space, action__startswith="card_").exists()
