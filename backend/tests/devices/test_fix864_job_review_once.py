"""REVIEW-864 / D03-R6 race 2: two concurrent reports of one held job must tell staff once.

``notify_job_review`` checks ``exists()`` and then inserts a ``job.review_needed`` event. Two reports that both pass
the check used to insert two rows (each with a random operation id, so ``adapter_event_once`` never fired) and send
two staff notices. The operation id is now derived from the job, so the unique constraint decides the race. The
interleaving is reproduced by making the pre-check blind, exactly as it is for the loser of a real race.
"""
from unittest import mock

import pytest
from django.db.models import QuerySet

from apps.devices import adapter_notifications
from apps.devices.adapter_notifications import JOB_REVIEW, notify_job_review
from apps.devices.models import AdapterEvent, PrinterJob
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, lease_and_ack, report

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_second_review_notice_that_passed_the_precheck_collides_on_the_constraint():
    case = dispatched("fix864-job-review")
    job = lease_and_ack(case)
    _body, first = report(case, job, outcome="failed", failure_reason="nozzle_clog", percent_complete=40)
    assert first.status_code == 200, first.data
    held = PrinterJob.objects.get(pk=job["job_id"])
    rows = AdapterEvent.objects.filter(event_type=JOB_REVIEW, data__job_id=str(held.pk))
    assert rows.count() == 1

    real_exists = QuerySet.exists

    def blind_exists(queryset):
        return False if queryset.model is AdapterEvent else real_exists(queryset)

    with mock.patch.object(QuerySet, "exists", blind_exists), \
            mock.patch.object(adapter_notifications, "_send_review") as sent:
        assert notify_job_review(held, "failed") is False

    assert rows.count() == 1
    sent.assert_not_called()
