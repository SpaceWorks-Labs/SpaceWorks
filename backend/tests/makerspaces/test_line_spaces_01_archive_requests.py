from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.makerspaces import archive_requests
from apps.makerspaces.models import MakerspaceArchiveRequest
from tests.makerspaces.test_archive_requests import manager, space


@pytest.mark.django_db
def test_archive_request_check_only_queries_existence_of_history(monkeypatch):
    makerspace = space("archive-history-bounded")
    actor = manager(makerspace)
    monkeypatch.setattr(archive_requests, "schedule_created", lambda pk: None)
    MakerspaceArchiveRequest.objects.create(
        makerspace=makerspace, requested_by=actor, reason="Old request",
        status=MakerspaceArchiveRequest.Status.WITHDRAWN, resolved_at=timezone.now(),
    )
    MakerspaceArchiveRequest.objects.filter(makerspace=makerspace).update(
        requested_at=timezone.now() - timedelta(hours=2),
    )

    with CaptureQueriesContext(connection) as queries:
        created = archive_requests.create(makerspace, actor, "Current request")

    assert created.status == MakerspaceArchiveRequest.Status.PENDING
    reads = [query["sql"].upper() for query in queries
             if query["sql"].startswith("SELECT") and "makerspaces_makerspacearchiverequest" in query["sql"]]
    assert len(reads) == 2
    assert all("LIMIT 1" in sql and "FOR UPDATE" not in sql for sql in reads)
