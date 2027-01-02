"""backend-B09 suspicion 3, database-free: one task that cannot be dispatched does not skip the rest of the tick."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.operations.cloud_jobs import beat


class BeatTickTests(SimpleTestCase):
    def test_later_tasks_are_dispatched_before_the_failure_is_raised(self):
        broken, healthy = MagicMock(key="broken", minutes=1), MagicMock(key="healthy", minutes=1)
        broken.resolve.return_value.apply_async.side_effect = RuntimeError("broker refused")
        scheduler = SimpleNamespace(_leader_context=object(), _leader=MagicMock(), app=None, max_interval=60)
        due = SimpleNamespace(is_due=lambda last: SimpleNamespace(is_due=True))
        with patch("apps.operations.models_cloud_jobs.CloudTaskState") as states, \
             patch("apps.operations.models_scheduling.PeriodicTaskRun") as runs, \
             patch("apps.operations.cloud_jobs.diagnostics.scheduler_heartbeat"), \
             patch.object(beat, "periodic_catalog", return_value=[broken, healthy]), \
             patch.object(beat, "maybe_schedule", return_value=due), \
             patch.object(beat.transaction, "atomic", side_effect=nullcontext):
            states.objects.filter.return_value = []
            runs.objects.select_for_update.return_value.get_or_create.side_effect = \
                lambda **kwargs: (MagicMock(last_run_at=None), False)
            with self.assertRaises(RuntimeError):
                beat.DatabaseScheduler.tick(scheduler)
        healthy.resolve.return_value.apply_async.assert_called_once()
