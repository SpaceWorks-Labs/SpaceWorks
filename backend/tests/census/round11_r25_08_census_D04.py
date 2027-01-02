"""Round 25 shard 08 (decisions 627, 760): retention CLEANUP primitives that own their transactions, so they run AUTOCOMMIT (``TRANSACTIONAL_CASES``, the decision 759 hook added in round 25).

``_retention_event`` opens the shared boundary and its own atomic block itself and the real delete runs outside any transaction, so these cannot be driven from the census's wrapping test transaction. The stored
instant is the scenario day's New York midnight; storage deletion and the quota counter are the only doubles.

* ``certificates.print_cleanup.cleanup_job``  a print job is cleaned only once ``expires_at <= now`` (a job expiring AT the clock is expired): one tick earlier nothing is deleted or stamped; at the clock the job is
                                              cancelled, ``cleaned_at = now`` and the next pass is ``now + 6 h`` (a second pass keeps ``cleaned_at`` and frees quota once)
"""
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_C = "events.certificates."


def cleanup_job(scenario, patch):
    from apps.events.certificates import print_cleanup
    from apps.events.certificates.print_models import BadgePrintJob, EventBadgeTemplateRevision
    from apps.makerspaces.models import Makerspace
    from apps.backup.models import DeploymentRecoveryState
    from tests.events.ticketing_helpers import event_space, open_event
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal"})
    end = scenario.bounds[1]
    space = event_space("r25-print-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    event = open_event(space)
    revision = EventBadgeTemplateRevision.objects.create(event=event, document={}, stock="cr80-landscape")
    deleted, free = [], Mock()
    patch.setattr(print_cleanup.print_storage, "delete", lambda object_key: deleted.append(object_key))
    patch.setattr(print_cleanup, "release_storage_locked", free)
    for at, expired in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        job = BadgePrintJob.objects.create(event=event, operation_id=uuid4(), request_sha256="a" * 64, fields_sha256="b" * 64, template={}, template_revision=revision,
                                           stock=revision.stock, registration_ids=[], object_key="print/r25-" + uuid4().hex, size_bytes=40, expires_at=end)
        deleted.clear()
        free.reset_mock()
        freeze(patch, at)
        assert print_cleanup.cleanup_job(job.pk) is expired, (scenario.name, at)
        job.refresh_from_db()
        if not expired:
            assert (job.state, job.cleaned_at, deleted, free.call_count) == ("queued", None, [], 0), (scenario.name, at)
            continue
        assert (job.state, job.cleaned_at, job.next_cleanup_at) == ("cancelled", at, at + timedelta(hours=6)), (scenario.name, at)
        assert deleted == [job.object_key] and free.call_count == 1, (scenario.name, at, deleted)
        freeze(patch, at + timedelta(hours=1))
        assert print_cleanup.cleanup_job(job.pk) is True  # idempotent: quota is freed once, cleaned_at keeps the first instant
        job.refresh_from_db()
        assert (job.cleaned_at, free.call_count) == (at, 1), (scenario.name, at)


CASES = {key(_C + "print_cleanup", "cleanup_job"): cleanup_job}
TRANSACTIONAL_CASES = frozenset(CASES)
