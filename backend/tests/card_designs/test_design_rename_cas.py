from copy import deepcopy

import pytest

from apps.audit.models import AuditLog
from tests.card_designs.flow_cd_world import build, override, pair, send

pytestmark = pytest.mark.django_db


def test_rename_is_validated_under_the_revision_lock_and_audited():
    w = build("rename-cas")
    design = override(w)
    args = {"pk": design.pk}
    body = {"revision": design.revision, "document": design.document, "name": "New name"}
    stale = send(w.sm, "admin-card-design", args, {**body, "revision": design.revision + 1}, method="put")
    assert (stale.status_code, stale.data["revision"].code) == (409, "card_design_conflict")
    document = deepcopy(design.document)
    document["watermark"] = 1
    invalid = send(w.sm, "admin-card-design", args, {**body, "document": document}, method="put")
    assert (invalid.status_code, invalid.data["watermark"].code) == (400, "invalid")
    old_name = design.name
    design.refresh_from_db()
    assert (design.name, design.revision) == (old_name, body["revision"])
    assert not AuditLog.objects.filter(action="card_design.saved", target_id=str(design.pk)).exists()

    renamed = send(w.sm, "admin-card-design", args, body, method="put")
    assert pair(renamed) == (200, None)
    design.refresh_from_db()
    assert (design.name, design.revision) == ("New name", body["revision"] + 1)
    saved = AuditLog.objects.get(action="card_design.saved", target_id=str(design.pk))
    assert saved.meta["name"] == "New name"
