"""A zero new-export budget cannot hide an existing completed archive."""
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.data_export.models import DataExportJob
from tests.accounts.account_factories import make_staff
from tests.data_export.test_api import available_job, detail_url, list_url
from tests.inventory.test_creator_limit_concurrency_cx7 import callers
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_data_export]


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
def test_zero_export_budget_preserves_completed_job_and_refuses_before_enqueue(surface, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("wp6-export-zero")
    space.resource_limit_overrides = {"data_exports": 0}
    space.save(update_fields=["resource_limit_overrides"])
    caller = callers(space, surface, settings, monkeypatch)[0]
    actor = make_staff(space, username="wp6-export-requester")
    job = available_job(space, actor, manifest={"rows": {"inventory.InventoryProduct": 1}})
    original = DataExportJob.objects.filter(pk=job.pk).values().get()
    before = AuditLog.objects.count()
    enqueue = Mock()
    monkeypatch.setattr("apps.data_export.views.dispatch", enqueue)
    refused = caller.post(list_url(space), {}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (400, "limit_reached")
    enqueue.assert_not_called()
    assert DataExportJob.objects.filter(makerspace=space).count() == 1
    assert DataExportJob.objects.filter(pk=job.pk).values().get() == original
    assert AuditLog.objects.count() == before
    detail = caller.get(detail_url(space, job))
    assert detail.status_code == 200
    assert (detail.data["id"], detail.data["status"], detail.data["manifest"]) == (
        str(job.pk), "available", job.manifest)
    listing = caller.get(list_url(space))
    assert listing.status_code == 200
    assert [row["id"] for row in listing.data] == [str(job.pk)]
    assert AuditLog.objects.count() == before
