"""Live file, machine profile, page-editor and Slack inputs for the D07 role matrix."""
from datetime import timedelta
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4


PREVIEW = ("inventory-import-preview", "POST")
SHEET = ("inventory-import-sheet", "POST")
CONSUMABLES = ("machine-type-consumables", "GET")
TEMPLATES = ("machine-type-templates", "POST")
EDITOR = ("makerspace-public-page-editor", "PUT")
HANDLE = ("makerspace-public-page-handle", "PUT")
AVAILABILITY = ("makerspace-public-page-handle-availability", "GET")
SLACK = ("notification-slack-install", "POST")
CASES = {PREVIEW, SHEET, CONSUMABLES, TEMPLATES, EDITOR, HANDLE, AVAILABILITY, SLACK}


def import_upload(case):
    # 1290 sweep: send the file format each live import reader accepts; backend/apps/admin_api/views_bulk.py:59-73 and views_bulk_sheet.py:42-57
    from django.core.files.uploadedfile import SimpleUploadedFile

    row = {"name": "D07 imported clamp", "total_quantity": 2, "available_quantity": 2}
    if case == PREVIEW:
        raw = "name,total_quantity,available_quantity\nD07 imported clamp,2,2\n".encode()
        return SimpleUploadedFile("inventory.csv", raw, "text/csv"), row
    from openpyxl import Workbook

    workbook = Workbook()
    workbook.active.append(list(row))
    workbook.active.append(list(row.values()))
    with BytesIO() as output:
        workbook.save(output)
        raw = output.getvalue()
    return SimpleUploadedFile("inventory.xlsx", raw, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), row


def page_control(case, world):
    # 1290 sweep: address the actual owner, use its current draft version and respect the handle cooldown; backend/apps/makerspaces/public_page_services.py:14-21,54-71,104-118 and public_page_handles.py:30-36
    from apps.makerspaces.public_page_services import read_editor

    state = read_editor("makerspace", world.space.pk, actor=world.actor)
    bindings = {"pk": world.space.pk}
    version = state["version"]
    if case == EDITOR:
        draft = {**state["document"], "accent_choice": "maker_teal"}
        return bindings, {"version": version, "document": draft}, None, (world.space.pk, version + 1)
    if case == HANDLE:
        # 1290 sweep: model a handle held beyond the cooldown so the live writer performs a genuine rename; backend/apps/makerspaces/public_page_handles.py:28-44
        from django.utils import timezone
        from apps.makerspaces.models_profiles import PublicHandle
        from apps.makerspaces.public_profile_handles import HANDLE_COOLDOWN

        PublicHandle.objects.filter(makerspace=world.space).update(
            changed_at=timezone.now() - HANDLE_COOLDOWN - timedelta(days=1))
        handle = f"d07-editor-{uuid4().hex[:10]}"
        return bindings, {"version": version, "handle": handle}, None, (world.space.pk, version + 1, handle)
    handle = f"d07-available-{uuid4().hex[:10]}"
    return bindings, None, {"handle": handle}, handle


def slack_config(world, settings):
    # 1290 sweep: configure local encrypted Slack app credentials and the registered redirect URI; backend/apps/integrations/notification_slack_views.py:177-191 and notification_slack_oauth.py:21-28
    from cryptography.fernet import Fernet
    from apps.integrations.models_endpoints import ChannelConfiguration

    if not settings.API_CLIENT_ENC_KEY:
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.NOTIFICATION_SLACK_REDIRECT_URI = "https://d07.example.test/slack/callback"
    config, _ = ChannelConfiguration.objects.get_or_create(
        makerspace=world.space, channel="slack", defaults={"provider": "slack"})
    config.set_credentials({"client_id": "123.456", "client_secret": "d07-test-secret", "signing_secret": "d07-test-signing"})
    config.save(update_fields=["credentials", "updated_at"])
    return config


def control(case, world, settings):
    if case in {PREVIEW, SHEET}:
        upload, row = import_upload(case)
        return {}, {"file": upload}, None, row
    if case in {EDITOR, HANDLE, AVAILABILITY}:
        return page_control(case, world)
    if case == SLACK:
        return {}, None, None, slack_config(world, settings)
    if case == CONSUMABLES:
        # 1290 sweep: seed a consumable on the same local machine type that the route addresses; backend/apps/machines/views_consumable_profiles.py:50-53 and consumable_profile_services.py:81-95
        from apps.machines import consumable_profile_services
        from apps.machines.consumable_profiles import Unit
        kind = world.objects["machines.MachineType"]
        row = consumable_profile_services.create(world.actor, world.space, kind,
            {"key": "d07_calibration_supply", "name": "D07 calibration supply", "unit": Unit.PIECE})
        return {"type_id": kind.pk}, None, None, row
    # 1290 sweep: save a template with a supported version and sections; backend/apps/machines/views_consumable_profiles.py:116-127 and template_spec.py:63-75
    return {}, {"key": "d07_calibration", "name": "D07 calibration", "spec": {"version": 1}}, None, "d07_calibration"


def assert_control(case, response, witness):
    # 1290 sweep: require the specific row, page revision, or OAuth challenge behind the declared success; backend/apps/admin_api/bulk_import_preview.py:12-41, backend/apps/makerspaces/public_page_services.py:124-146 and backend/apps/integrations/notification_slack_oauth.py:41-57
    data = response.data
    if case == PREVIEW:
        assert data["valid"] is True and data["errors"] == []
        assert data["summary"]["create"] == 1 and data["rows"][0]["action"] == "create"
        assert {key: data["rows"][0]["data"][key] for key in witness} == witness
    elif case == SHEET:
        assert data["rows"] == [witness]
    elif case == CONSUMABLES:
        assert (witness.pk, witness.key) in {(row["id"], row["key"]) for row in data}
    elif case == TEMPLATES:
        assert (data["key"], data["spec"], data["is_builtin"]) == (witness, {"version": 1}, False)
    elif case == EDITOR:
        assert (data["owner_id"], data["version"]) == witness
        assert data["draft_revision_id"] and data["document"]["accent_choice"] == "maker_teal"
    elif case == HANDLE:
        assert (data["owner_id"], data["version"], data["handle"]) == witness
    elif case == AVAILABILITY:
        assert data == {"handle": witness, "available": True}
    elif case == SLACK:
        url = urlsplit(data["connect_url"])
        query = parse_qs(url.query)
        assert (url.scheme, url.netloc, url.path) == ("https", "slack.com", "/oauth/v2/authorize")
        assert query["client_id"] == [witness.get_credentials()["client_id"]] and query["state"][0]
        assert response["Cache-Control"] == "no-store"
