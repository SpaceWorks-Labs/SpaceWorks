"""A failing readiness probe says why in the logs, once per change of state (no database)."""
from types import SimpleNamespace

from apps.backup import host_readiness
from apps.operations import views_health


def test_two_failing_probes_write_one_record_and_a_recovery_arms_it_again(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    records, state = [], {"down": True}

    def ready(path):
        if state["down"]:
            raise host_readiness.HostReadinessError("Database migrations are not at the application leaves.")

    monkeypatch.setattr(host_readiness, "assert_host_ready", ready)
    monkeypatch.setattr(views_health, "_assert_encryption_ready", lambda: None)
    monkeypatch.setattr(views_health, "_may_read_readiness_detail", lambda request: False)
    monkeypatch.setattr(views_health, "_unavailable", None)
    monkeypatch.setattr(views_health, "logger", SimpleNamespace(error=lambda event, extra: records.append((event, extra))))

    def probe():
        return views_health.ReadinessView().get(SimpleNamespace()).status_code

    assert [probe(), probe()] == [503, 503]
    assert records == [("readiness_unavailable", {
        "error_class": "HostReadinessError",
        "reason": "Database migrations are not at the application leaves."})]
    state["down"] = False
    assert probe() == 200
    state["down"] = True
    assert probe() == 503 and len(records) == 2
