"""#183B gap 13: a report whose source module or capability is off is HIDDEN, not listed disabled."""

import pytest
from django.urls import reverse

from apps.operations.report_registry import REPORT_DEFINITIONS
from apps.operations.report_sources import definition_live
from tests.module_helpers import disable_module
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def _with_modules(slug, *modules):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"reports", *modules})
    space.save(update_fields=["enabled_modules"])
    return space


def _catalog(space, user):
    response = authenticated_client(user).get(reverse("report-catalog", args=[space.pk]))
    assert response.status_code == 200, response.data
    return {row["key"]: row for row in response.data["results"]}


def test_off_module_reports_are_absent_and_come_back_when_switched_on():
    space = _with_modules("reports-hidden", "bulk_import")
    manager = make_member("reports-hidden-manager", space)
    assert "import-quality" in _catalog(space, manager)

    disable_module(space, "bulk_import")
    rows = _catalog(space, manager)
    assert "import-quality" not in rows
    # Every listed row is live: nothing is shown disabled.
    assert all(row["available"] is True and row["unavailable_reason"] is None for row in rows.values())

    space.refresh_from_db()
    space.enabled_modules = sorted(set(space.enabled_modules) | {"bulk_import"})
    space.save(update_fields=["enabled_modules"])
    assert "import-quality" in _catalog(space, manager)


def test_definition_live_follows_modules_and_capabilities():
    space = _with_modules("reports-live")
    for definition in REPORT_DEFINITIONS:
        if definition.platform_only or definition.subject_kind:
            continue
        live = definition_live(space, definition)
        if definition.required_feature and definition.required_feature not in (space.enabled_features or []):
            assert live is False, definition.key


def test_schedules_of_hidden_reports_are_hidden_but_kept():
    from django.utils import timezone
    from apps.operations.models_report_schedules import ReportSchedule

    space = _with_modules("reports-schedules-hidden", "bulk_import")
    manager = make_member("reports-schedules-hidden-manager", space)
    ReportSchedule.objects.create(makerspace=space, report_key="import-quality", next_run_at=timezone.now(),
                                  created_by=manager)
    url = reverse("report-schedules", args=[space.pk])
    shown = authenticated_client(manager).get(url)
    assert shown.status_code == 200, shown.data
    assert "import-quality" in {row["report_key"] for row in shown.data.get("results", shown.data)}

    disable_module(space, "bulk_import")
    hidden = authenticated_client(manager).get(url)
    assert hidden.status_code == 200
    assert "import-quality" not in {row["report_key"] for row in hidden.data.get("results", hidden.data)}
    # Kept, and skipped by the runner rather than deleted.
    assert ReportSchedule.objects.filter(makerspace=space, report_key="import-quality").exists()


def test_each_listed_report_disappears_when_one_of_its_source_prerequisites_is_off():
    from collections import defaultdict

    from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
    from apps.operations.report_definitions_shop import SHOP_REPORT_DEFINITIONS
    from tests.modules.switch_matrix_helpers import CORE, MODULE_KEYS, live_space

    space = live_space("report-source-matrix", MODULE_KEYS)
    manager = make_member("report-source-matrix-manager", space)
    listed = _catalog(space, manager)
    modules, features = set(space.enabled_modules), set(space.enabled_features)
    by_source = defaultdict(set)
    for definition in REPORT_DEFINITIONS:
        if definition.key not in listed:
            continue
        for source in (*definition.required_modules, definition.required_feature):
            if source and source != "reports":
                by_source[source].add(definition.key)
    assert "import-quality" in by_source["bulk_import"]
    assert {definition.key for definition in SHOP_REPORT_DEFINITIONS} <= by_source["shop"]

    for source, report_keys in sorted(by_source.items()):
        keys = set(source.split("|"))
        if keys & (CORE - INVENTORY_ONLY_MODULES):
            continue  # At least one alternative is always installed and effective.
        if keys & CORE:
            keys -= CORE
            keys.add("loans.enabled")
        space.enabled_modules = sorted(modules - keys)
        space.enabled_features = sorted(features - keys)
        space.save(update_fields=["enabled_modules", "enabled_features"])
        visible = _catalog(space, manager)
        assert report_keys.isdisjoint(visible), (source, report_keys & visible.keys())

    space.enabled_modules, space.enabled_features = sorted(modules), sorted(features)
    space.save(update_fields=["enabled_modules", "enabled_features"])
    assert _catalog(space, manager).keys() == listed.keys()


@pytest.mark.parametrize("channel", ["telegram", "mattermost", "discord", "webhook"])
def test_communications_health_hides_only_the_off_room_channel(channel):
    from apps.integrations.models import NotificationDeliveryLog
    from apps.operations.reports_communications import build_communications_health

    space = _with_modules("reports-room-channel", channel, "slack")
    for key in (channel, "slack"):
        NotificationDeliveryLog.objects.create(
            makerspace=space, channel=key, feature="hardware_requests", event="accepted", status="sent",
        )

    def channels():
        return {row["channel"] for row in build_communications_health(space.pk).records}

    before = channels()
    assert {channel, "slack"} <= before
    original = list(space.enabled_modules)
    disable_module(space, channel)
    after = channels()
    assert after == before - {channel}
    assert NotificationDeliveryLog.objects.filter(makerspace=space, channel=channel).count() == 1
    space.enabled_modules = original
    space.save(update_fields=["enabled_modules"])
    assert channels() == before
