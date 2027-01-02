"""backend-B21 r8 F4: hand-written /control/ pages name people only with a personal data window."""
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.template.loader import render_to_string

from apps.backup import space_restore_people
from apps.backup.models import MakerspaceRestoreOperation
from apps.backup.serializers_space_restore import SpaceRestoreSerializer
from apps.makerspaces.models import Makerspace

PREVIEW = {
    "payments_without_subject": {"count": 2, "rows": [
        {"kind": "Booking", "name": "Laser room", "person": "Ada L", "amount": "12.00", "currency": "EUR",
         "outcome": "removed", "status": "paid"},
        {"kind": "Paid repair", "name": "Saw", "person": "", "amount": "5.00", "currency": "EUR",
         "outcome": "removed", "status": ""}]},
    "tickets_cancelled": [{"pk": 31, "kind": "ticket", "name": "Open day", "person": "Bea M"}],
}


def _operation():
    return SimpleNamespace(makerspace_id=4, preview=PREVIEW, stage="preview_ready", safety_archive_id=None)


@pytest.mark.parametrize("window", [False, True])
def test_the_restore_preview_names_people_only_with_a_window(monkeypatch, window):
    monkeypatch.setattr(space_restore_people, "pii_visible", lambda viewer, space: window and space == 4)
    shown = space_restore_people.as_seen_by(object(), 4, PREVIEW)
    page = render_to_string("admin/backup/space_restore.html", {
        "op": _operation(), "preview": shown, "space": SimpleNamespace(name="Lab", slug="lab", pk=4)})
    assert ("Ada L" in page) is window and ("Bea M" in page) is window
    assert "Laser room" in page and "12.00" in page and "Open day" in page
    assert window or "#31" in page  # the ticket can still be looked up
    assert PREVIEW["tickets_cancelled"][0]["person"] == "Bea M"  # the stored preview keeps the names
    assert shown["payments_without_subject"]["rows"][1]["person"] == ""


def test_the_staff_console_answer_follows_the_same_rule(monkeypatch):
    monkeypatch.setattr(space_restore_people, "pii_visible", lambda viewer, space: False)
    row = MakerspaceRestoreOperation(makerspace=Makerspace(pk=4, name="Lab", slug="lab"), preview=PREVIEW, report=PREVIEW)
    answer = SpaceRestoreSerializer(row, context={"request": SimpleNamespace(user=object())}).data
    text = str(answer["preview"]) + str(answer["report"])
    assert "Ada L" not in text and "Bea M" not in text and "Laser room" in text


# Every hand-written page of /control/ and what it shows about people. A new one is added here after a look at it.
OWN_PAGES = {
    "accounts_user_pii_reveal": "the user name, and the form that opens a window",
    "auth_user_password_change": "the user name",
    "accounts_nativeappregistration_mobile_readiness": "nobody",
    "makerspaces_makerspace_create_staff_account": "what the administrator types",
    "makerspaces_makerspace_capability_purge": "counts",
    "makerspaces_makerspace_security": "user names, and the administrator's own reason",
    "makerspaces_makerspace_backup": "backups, nobody",
    "makerspaces_makerspace_space_restore": "display names, only with a window (space_restore_people)",
    "makerspaces_makerspace_keys": "keys, nobody",
    "inventory_inventoryproduct_bulk_import": "stock, nobody",
    "hardware_requests_hardwarerequest_review": "the requester and what it is for, only with a window",
    "operations_stocktakesession_count": "stock, nobody",
    "backup_backuparchive_notice": "backups, nobody",
    "backup_platformbackupsettings_console": "backups, nobody",
    "backup_backupkeyfingerprint_keys": "keys, nobody",
    "tenant_migration_selfhostmoverequest_run": "the space's own note about its move",
    "hosting_requests_hostingrequest_create_makerspace": "the applicant, who writes to the platform itself",
    "managed_hosting_spacehostingtype_limits": "limits, nobody",
}


def test_every_hand_written_page_is_listed():
    admin.autodiscover()
    found = set()
    for model, page in admin.site._registry.items():
        base = f"{model._meta.app_label}_{model._meta.model_name}_"
        usual = {base + name for name in ("changelist", "add", "delete", "change", "history", "autocomplete")}
        found |= {url.name for url in page.get_urls() if url.name} - usual
    assert found == set(OWN_PAGES), "Look at what the page shows about people, mask it, then list it here."
