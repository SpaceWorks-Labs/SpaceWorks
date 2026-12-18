"""Storage custody still counts receipts alongside unresolved print resources."""

import pytest
from django.utils import timezone

from apps.events.certificates.print_models import BadgePrintCleanupReceipt, BadgePrintResource
from apps.makerspaces.storage_events_programme import accounted_print_bytes

from .test_print_policy import desk  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_null_print_resource_key_does_not_exclude_unreleased_receipt(desk):
    event, _, registration, job, _ = desk
    now = timezone.now()
    BadgePrintResource.objects.create(job=job, registration=registration, kind="photo", object_key=None,
                                     size_bytes=0, expires_at=job.expires_at)
    bytes_in_graph = accounted_print_bytes(event.makerspace)
    BadgePrintCleanupReceipt.objects.create(
        makerspace_id_snapshot=event.makerspace_id, event_id_snapshot=event.pk, object_key="print/custody",
        size_bytes=79, not_before=now, next_attempt_at=now)
    assert accounted_print_bytes(event.makerspace) == bytes_in_graph + 79
