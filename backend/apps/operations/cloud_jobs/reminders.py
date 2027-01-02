"""Resume one reminder source at a time, reserving room for committed dispatch."""
from dataclasses import replace
import logging

from django.utils import timezone

from . import bounded
from .contracts import BudgetExpired, ChunkResult, JobsUnavailable

logger = logging.getLogger(__name__)


def chunk(context):
    from apps.operations.reminder_registry import registered_sources
    from apps.operations.reminder_sweeper import run_reminder_sweep
    from apps.integrations.broadcasts_worker import resume_broadcasts
    from apps.notifications.retention import run_notification_retention
    sources = registered_sources()
    phases = ["retention", "broadcasts", *(source.key for source in sources)]
    states = dict(context.checkpoint.get("states", {}))
    done = set(context.checkpoint.get("done", []))
    index = int(context.checkpoint.get("next", 0)) % len(phases)
    processed = 0
    start = index
    failed, error = False, context.checkpoint.get("failed", "")
    checkpoint = context.checkpoint
    try:
        for offset in range(len(phases)):
            position = (start + offset) % len(phases)
            phase = phases[position]
            if phase in done:
                continue
            context.check()
            if processed >= context.limit:
                break
            inner = replace(context, checkpoint=states.get(phase, {}), limit=context.limit - processed)
            if phase == "retention":
                callback = lambda: run_notification_retention(now=timezone.now(), limit=3)
            elif phase == "broadcasts":
                callback = resume_broadcasts
            else:
                # Reserve turns for committed dispatch after subject discovery.
                callback = lambda: run_reminder_sweep(limit=3, source_keys=(phase,))
            try:
                result = bounded.invoke(inner, callback)
            except JobsUnavailable:
                raise
            except Exception as exc:
                failed = True
                logger.warning("reminder_phase_failed", extra={"phase": phase, "error_type": type(exc).__name__})
                done.add(phase)
                states.pop(phase, None)
            else:
                processed += result.processed
                error = error or result.error
                if result.complete:
                    done.add(phase)
                    states.pop(phase, None)
                else:
                    states[phase] = result.checkpoint
            index = (position + 1) % len(phases)
            checkpoint = {"next": index, "states": states, "done": sorted(done),
                          **({"failed": error} if error else {})}
            if context.persist_checkpoint is not None:
                context.persist_checkpoint(ChunkResult(False, checkpoint).checkpoint)
    except BudgetExpired:
        pass
    complete = set(phases) <= done
    return ChunkResult(complete, {} if complete else checkpoint, processed,
                       failed=failed or complete and bool(error), error=error)
