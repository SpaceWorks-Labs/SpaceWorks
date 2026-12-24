"""The runbook only names log events the code writes (an alert on a misspelt one never fires)."""
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
RUNBOOK = BACKEND.parent / "docs" / "hosting" / "monitoring.md"
EVENT = re.compile(r"`([a-z]+(?:_[a-z]+)+)`")
# Field names and columns the page mentions that are not log events.
NOT_EVENTS = {"processed_at", "error_type", "error_class", "run_scheduled_tasks"}


def test_every_log_event_in_the_runbook_exists():
    named = {name for name in EVENT.findall(RUNBOOK.read_text(encoding="utf-8"))
             if not name.startswith("spaceworks_")} - NOT_EVENTS
    source = "".join(path.read_text(encoding="utf-8") for path in (BACKEND / "apps").rglob("*.py"))
    assert {"transient_email_gave_up", "fanout_job_dead"} <= named
    logged = set(re.findall(r'\.(?:debug|info|warning|error|exception|critical)\(\s*"([a-z0-9_]+)', source))
    assert sorted(named - logged) == []
