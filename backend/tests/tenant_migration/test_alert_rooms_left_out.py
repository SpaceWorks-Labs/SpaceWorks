"""An alert room that is a secret web address stays on the old server, is named in the report and stops nothing."""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.audit.services import record
from apps.integrations.models_destinations import WEBHOOK_CHANNELS
from apps.integrations.notification_enums import ChatNotificationChannel
from apps.tenant_migration import alert_rooms_left_out, organization_links
from apps.tenant_migration.import_report_lines import report_lines
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.omitted_fields import OMITTED_FIELD_RECONSTRUCTIONS
from apps.tenant_migration.row_dispositions import row_disposition
from apps.tenant_migration.semantic_remap import remap_semantic_references
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture

ROOM = "integrations.NotificationDestination"
SCOPE = "integrations.DestinationCategoryScope"
CHANNELS = [channel.value for channel in ChatNotificationChannel]
SECRET = {channel.value for channel in WEBHOOK_CHANNELS}


class Archive:
    def __init__(self, **tables):
        self.tables = {label.replace("__", "."): rows for label, rows in tables.items()}

    def rows(self, label):
        return iter(self.tables.get(label, ()))


def _archive():
    return Archive(
        integrations__NotificationDestination=[
            {"id": str(number), "channel": channel, "label": f"Room {channel}"}
            for number, channel in enumerate(CHANNELS, 1)],
        integrations__DestinationCategoryScope=[
            {"id": str(number * 10), "destination_id": str(number), "category_id": "1"}
            for number, _channel in enumerate(CHANNELS, 1)])


def test_only_telegram_holds_no_secret_address():
    """A new channel has to be looked at here: does its row survive without what an archive leaves out?"""
    assert set(CHANNELS) - SECRET == {"telegram"}
    assert (ROOM, "webhook_url") in OMITTED_FIELD_RECONSTRUCTIONS


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_room_without_its_address_gets_no_row(channel):
    row = {"id": "1", "channel": channel, "label": "Laser room"}
    wanted = "drop" if channel in SECRET else "insert"
    assert row_disposition(ROOM, row, SimpleNamespace(get=lambda *_args: None)) == wanted


def test_the_scopes_of_such_a_room_stay_behind_with_it():
    archive = _archive()
    gone = organization_links.with_rows_pointing_at(archive, alert_rooms_left_out.left_out(archive))
    numbers = {str(number) for number, channel in enumerate(CHANNELS, 1) if channel in SECRET}
    assert gone == {ROOM: numbers, SCOPE: {f"{number}0" for number in numbers}}


def test_the_report_names_each_by_channel_and_label():
    rooms = alert_rooms_left_out.named(_archive().rows(ROOM))
    assert rooms == [{"channel": channel, "label": f"Room {channel}"} for channel in sorted(SECRET)]
    lines = list(report_lines({"alert_rooms_left_out": rooms}))
    assert "Enter them again under Alert rooms" in lines[0]
    assert lines[1:] == [f"- {channel}: Room {channel}" for channel in sorted(SECRET)]
    assert list(report_lines({"alert_rooms_left_out": []})) == []


def test_the_history_of_such_a_room_keeps_its_old_number_as_text():
    def lookup(model, source_pk):
        raise AssertionError(f"looked up {model._meta.label} {source_pk}, which gets no row here")

    references = SimpleNamespace(left_out={ROOM: {"1"}}, get=lambda *_args: None, unresolved_audit_meta_ids=0,
                                 absent_references=set())
    source = {"id": "30", "actor_id": "2", "action": "notification.destination_created", "meta": {},
              "target_type": ROOM.lower(), "target_id": "1"}
    row = dict(source, meta={})
    remap_semantic_references("audit.AuditLog", source, row, SimpleNamespace(lookup=lookup), references)
    assert row["target_id"] == ""
    assert row["meta"]["source_target_provenance"]["id"].endswith("1")
    assert references.absent_references == {("audit.AuditLog", ROOM, "1")}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("channel", CHANNELS)
def test_a_space_moves_with_a_room_of_each_channel(memory_objects, channel):  # noqa: F811
    """Needs PostgreSQL. A scope, a report and two history entries point at the room."""
    def prepare(space, user, _request):
        room = apps.get_model(ROOM)(makerspace=space, channel=channel, label="Laser room")
        if channel == "telegram":
            room.telegram_chat_id = "-100123"
        else:
            room.set_webhook_url("https://hooks.example.test/secret")
        room.save()
        category = apps.get_model("inventory.Category").objects.create(
            makerspace=space, name="Lasers", slug="lasers-moved")
        apps.get_model(SCOPE).objects.create(destination=room, category=category)
        apps.get_model("integrations.NotificationDeliveryLog").objects.create(
            makerspace=space, channel=channel, destination=room, destination_label=room.label,
            feature="hardware_requests", event="request_created", text_body="New request")
        for action in ("notification.destination_created", "notification.destination_updated"):
            record(user, action, makerspace=space, target=room, meta={"destination_id": room.pk})

    with enabled_encryption():
        user, source = make_user(f"room-{channel}"), make_space(f"room-{channel}")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            case.release_non_regenerable_identities()
            result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                        target_identity={"name": "Moved", "slug": f"room-{channel}-moved"})
            case.job.refresh_from_db()
            report = case.job.materialization_report
    space = result.target_makerspace_id
    rooms = apps.get_model(ROOM).objects.filter(makerspace_id=space)
    scopes = apps.get_model(SCOPE).objects.filter(destination__makerspace_id=space)
    history = apps.get_model("audit.AuditLog")._base_manager.filter(
        makerspace_id=space, action__startswith="notification.destination_")
    assert history.count() == 2
    if channel in SECRET:
        assert not rooms.exists() and not scopes.exists()
        assert result.dropped[ROOM] == result.dropped[SCOPE] == 1
        assert report["alert_rooms_left_out"] == [{"channel": channel, "label": "Laser room"}]
        assert {row.target_id for row in history} == {""}
    else:
        room = rooms.get()
        assert room.telegram_chat_id == "-100123" and room.is_active is False
        assert scopes.count() == 1 and report["alert_rooms_left_out"] == []
        assert {row.target_id for row in history} == {str(room.pk)}


@pytest.mark.django_db
def test_a_dump_names_the_rooms_it_leaves_behind():
    """Needs PostgreSQL."""
    from apps.tenant_migration.tenant_dump_source_projection import project_makerspace_source

    space, other = make_space("room-dump"), make_space("room-dump-other")
    for place, channel in ((space, "slack"), (space, "telegram"), (other, "discord")):
        room = apps.get_model(ROOM)(makerspace=place, channel=channel, label=f"Room {channel}")
        if channel == "telegram":
            room.telegram_chat_id = "-100123"
        else:
            room.set_webhook_url("https://hooks.example.test/secret")
        room.save()
    projection = project_makerspace_source(space.pk, capture_id="rooms")
    assert [row["channel"] for row in projection.rows[ROOM]] == ["telegram"]
    assert projection.left_behind["alert_rooms"] == [{"channel": "slack", "label": "Room slack"}]


@pytest.mark.parametrize("left_behind,shown", [
    ({"alert_rooms": [{"channel": "slack", "label": "Laser room"}]}, "slack: Laser room"), ({}, "-")])
def test_the_page_of_a_dump_shows_them(left_behind, shown):
    from django.contrib import admin

    from apps.tenant_migration.models import TenantDumpCapture

    page = admin.site._registry[TenantDumpCapture]
    assert "alert_rooms_left_behind" in page.readonly_fields
    assert page.alert_rooms_left_behind(SimpleNamespace(manifest={"left_behind": left_behind})) == shown
