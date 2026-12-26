"""The superadmin's per-space report export job, ticket and download routes (backend-B01-r2 F11)."""
from io import BytesIO
from urllib.parse import urlencode

import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.pii_access import open_grant
from apps.operations import report_export_jobs, views_report_export_jobs
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_product, make_user
from tests.stage4.helpers import bearer_client

pytestmark = pytest.mark.django_db
KEY = "recently-added"


@pytest.fixture
def files(monkeypatch):
    stored = {}
    monkeypatch.setattr(views_report_export_jobs, "dispatch", lambda *args: None)
    monkeypatch.setattr(report_export_jobs, "store_report_stream",
                        lambda key, file, fmt: stored.setdefault(key, file.read()))
    monkeypatch.setattr(views_report_export_jobs, "open_report_stream", lambda key: BytesIO(stored[key]))
    return stored


def _url(kind, space_id, job_id=None):
    args = [space_id, KEY] if job_id is None else [space_id, KEY, job_id]
    return reverse(f"platform-tenant-report-{kind}", args=args)


def test_platform_export_is_queued_ticketed_downloaded_and_refused(files):
    space = live_space("f11-ptr", MODULE_KEYS)
    other = live_space("f11-ptr-away", MODULE_KEYS)
    make_product(space, "Exported row")
    platform = make_user("f11-ptr-root", role=User.Role.SUPERADMIN, is_staff=True)
    # Real browser sessions: a download ticket is cut from the signed access token of a live session.
    root = bearer_client(platform, recent=True)
    manager = bearer_client(staff_account(space, "f11-ptr-manager", "space_manager"), recent=True)

    denied = manager.post(f"{_url('job', space.pk)}?format=csv")
    assert denied.status_code in {403, 404}, denied.status_code
    closed = root.post(f"{_url('job', space.pk)}?format=csv")
    assert (closed.status_code, closed.data["code"]) == (403, "pii_access_required")
    open_grant(platform, space, "Checking the export of this space.")
    queued = root.post(f"{_url('job', space.pk)}?format=csv")
    assert (queued.status_code, queued.data["status"]) == (202, "queued"), queued.data
    job_id = queued.data["id"]
    report_export_jobs.run_export_job(job_id)

    for kind in ("ticket", "download"):
        assert manager.post(_url(kind, space.pk, job_id)).status_code in {401, 403, 404}
        assert root.post(_url(kind, other.pk, job_id)).status_code in {401, 404}
    ticket = root.post(_url("ticket", space.pk, job_id))
    assert ticket.status_code == 200, ticket.data
    sent = root.post(_url("download", space.pk, job_id), urlencode({"ticket": ticket.data["ticket"]}),
                     content_type="application/x-www-form-urlencoded")
    assert sent.status_code == 200 and b"Exported row" in b"".join(sent.streaming_content)

    space.enabled_modules.remove("reports")
    space.save(update_fields=["enabled_modules"])
    assert root.post(f"{_url('job', space.pk)}?format=csv").status_code == 404
    for kind in ("ticket", "download"):
        assert root.post(_url(kind, space.pk, job_id)).status_code >= 400
