"""One due row has one effect when the scheduled task itself runs, not only the function under it."""
from datetime import timedelta

import pytest
from django.utils import timezone


@pytest.mark.django_db(transaction=True)
def test_the_print_cleanup_task_deletes_one_due_file(monkeypatch):
    from apps.events.certificates import print_custody
    from apps.events.certificates.print_models import BadgePrintCleanupReceipt
    from apps.events.tasks_recovery import sweep_print_cleanup_task
    from tests.events.programme.uploads.test_retained_recovery import normal
    from tests.events.ticketing_helpers import event_space

    normal()
    space = event_space("job-effect-print-cleanup")
    due = timezone.now() - timedelta(minutes=1)
    row = BadgePrintCleanupReceipt.objects.create(
        makerspace_id_snapshot=space.pk, event_id_snapshot=999, object_key="events/badge-print/due.pdf",
        size_bytes=0, not_before=due, next_attempt_at=due)
    deleted = []
    monkeypatch.setattr(print_custody.print_storage, "delete", deleted.append)

    assert sweep_print_cleanup_task()["purged_jobs"] == 1

    row.refresh_from_db()
    assert deleted == [row.object_key] and row.released and row.cleaned_at
