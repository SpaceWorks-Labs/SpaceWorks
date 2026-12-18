"""Series-owned website controls sharing the event website command builder."""
from datetime import timedelta

from tests.census.adapters import d07_sweep_batch07_events as website


ASSETS = {("admin-series-website-asset-detail", method) for method in ("GET", "DELETE")}
CASES = ASSETS | {("admin-series-website-content", "PUT"), ("admin-series-website-release", "POST"),
                  ("admin-series-website-delay", "POST")}


def event_case(case):
    name, method = case
    return name.replace("admin-series-", "admin-event-", 1), method


def command(case, world, objects):
    # 1290 sweep: use the series' own page, real revision, session alias and published lifecycle; backend/apps/events/views_website_admin.py:65-95,123-133 and services_website.py:213-236
    from django.utils import timezone
    from apps.events.services_series import publish_series
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch06_series import create_series

    name, _method = mapped = event_case(case)
    with boundary_tenant_write(world.space.pk):
        series, _ = create_series(world, timezone.now() + timedelta(days=3))
        if name == website.RELEASE:
            publish_series(series, actor=world.actor)
            series.refresh_from_db()
    bindings, body, witness = website.website_command(world, series, mapped, objects)
    return bindings, body, None, witness


def assert_control(op, response, witness):
    # 1290 sweep: reuse the exact image, revision and session checks for the series mount; backend/apps/events/urls_website.py:17-21
    from types import SimpleNamespace

    name, method = event_case((op.bare_name, op.method))
    website.assert_control(SimpleNamespace(bare_name=name, method=method), response, witness)
