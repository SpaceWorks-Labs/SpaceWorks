"""Every kind of thing that lets somebody into an account has a decided answer (``account_access_kinds``)."""

from types import SimpleNamespace

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import models
from django.test.utils import isolate_apps

from apps.accounts import account_access_kinds as kinds
from apps.accounts import security_not_me_links, security_not_me_methods


def _found(extra=()):
    return kinds.discovered([*apps.get_models(include_auto_created=True), *extra], get_user_model(),
                            apps.get_model("makerspaces.MakerspaceMembership"))


def test_every_kind_is_decided_and_no_row_is_left_over():
    found = _found()
    assert found - set(kinds.KINDS) == set(), "Decide what \"This wasn't me\" does with these in account_access_kinds"
    assert set(kinds.KINDS) - found == set(), "These no longer exist"
    assert {decision for decision, *_why in kinds.KINDS.values()} <= {
        kinds.ENDED, kinds.UNDONE, kinds.KEPT, kinds.NO_ACCESS}
    assert all(row[1] for row in kinds.KINDS.values())


@isolate_apps("apps.accounts")
def test_a_new_kind_is_found_by_its_name_by_its_secret_and_behind_another_one():
    user = get_user_model()

    class GardenPasskey(models.Model):
        owner = models.ForeignKey(user, on_delete=models.CASCADE, related_name="+")

        class Meta:
            app_label = "accounts"

    class Doorbell(models.Model):
        owner = models.ForeignKey(user, on_delete=models.CASCADE, related_name="+")
        ring_token = models.CharField(max_length=9)

        class Meta:
            app_label = "accounts"

    class Spare(models.Model):
        passkey = models.ForeignKey("accounts.WebAuthnCredential", on_delete=models.CASCADE, related_name="+")
        secret = models.CharField(max_length=9)

        class Meta:
            app_label = "accounts"

    Spare._meta.get_field("passkey").remote_field.model = apps.get_model("accounts.WebAuthnCredential")
    new = _found([GardenPasskey, Doorbell, Spare]) - _found()
    assert new == {"accounts.GardenPasskey", "accounts.Doorbell", "accounts.Spare"}


@pytest.mark.parametrize("label", ["card_designs.WalletPass", "card_designs.CardVerifyToken",
                                   "makerspaces.MinorProfile", "data_export.DataExportJob"])
def test_a_kind_behind_a_card_a_guardian_and_a_requested_file_are_found(monkeypatch, label):
    monkeypatch.delitem(kinds.KINDS, label)
    assert _found() - set(kinds.KINDS) == {label}


def test_everything_the_links_module_ends_is_marked():
    assert {kinds.KINDS[label][0] for label, _ in security_not_me_links.CALENDARS} == {kinds.UNDONE}
    assert {kinds.KINDS[label][0] for label, _ in security_not_me_links.BROWSERS} == {kinds.ENDED}
    for label, owner in security_not_me_links.CALENDARS:
        columns = {field.name for field in apps.get_model(label)._meta.concrete_fields}
        assert {"created_at", "revoked_at", owner.split("__")[0]} <= columns
        assert "rotated_at" in columns or label == "maintenance.MaintenanceCalendarFeed"


def _cut_off_query(monkeypatch, **kwargs):
    from django.utils import timezone

    from apps.accounts.models import SecurityAlert

    queries = []
    monkeypatch.setattr("django.db.models.query.QuerySet.first", lambda rows: queries.append(str(rows.query)))
    alert = SecurityAlert(pk=4, user_id=7, kind="new_device", sent_at=timezone.now())
    assert security_not_me_methods._since(alert, **kwargs) == alert.sent_at
    return queries[0].split("WHERE", 1)[1]


def test_alerts_ended_since_the_address_changed_still_set_the_cut_off(monkeypatch):
    from django.utils import timezone

    plain = _cut_off_query(monkeypatch)
    assert '"used_at" IS NULL' in plain and '"used_at" >=' not in plain
    undone = _cut_off_query(monkeypatch, undo=SimpleNamespace(sent_at=timezone.now()))
    assert '"used_at" IS NULL OR' in undone and '"used_at" >=' in undone
    # Left out: only the row that never was a mail, not one whose mail was skipped for want of an address.
    assert "delivery_state" not in undone and '"kind" = email_changed' in undone and '"previous_email" = ' in undone
