"""RECOVER-PLATFORM (decision 1217): backup and restore surfaces CITE-AUDIT sent back to UNCOVERED, driven over HTTP.

* the offsite push on a deployment whose destinations are all retired, and the retire/test control actions on a
  retired row (the "refused rows" of those actions);
* the signed archive-notice page for an archive in every status, and the platform keys page on archives that can no
  longer be re-encrypted;
* tenancy of the per-space restore confirm/abort routes and of the per-space control pages (backup, keys, restore),
  each with the home object answering a non-404 (decision 1215).
"""
import uuid
from datetime import timedelta

import pytest
from django.core import signing
from django.test import Client
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import operator_notice
from apps.backup.models import BackupArchive, BackupDestination, BackupDestinationUpload
from apps.backup.models import MakerspaceRestoreOperation as Op
from tests.backup.offsite_test_support import make_destination
from tests.fixed_roles.helpers import staff_account
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin
from tests.r2_superadmin_local.rcp_control import post_action, super_client

pytestmark = pytest.mark.django_db
ARCHIVE = "backup.backuparchive"
ZERO = uuid.UUID(int=0)


def _errors(response):
    return [str(m) for m in get_messages(response.wsgi_request) if m.level_tag == "error"]


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


# ---------------------------------------------------------------- offsite destinations


def test_a_manual_push_with_only_retired_destinations_is_accepted_and_writes_nothing(monkeypatch):
    destination = make_destination("rcp-retired")
    root = api(superadmin("rcp-push-root"))
    assert root.post(reverse("admin-backup-destination-retire", args=[destination.pk])).status_code == 200
    monkeypatch.setattr("apps.backup.views_offsite.dispatch_offsite_push", lambda: True)
    response = root.post(reverse("admin-backup-destination-push"))
    assert response.status_code == 202
    destination.refresh_from_db()
    assert destination.retired_at is not None and not destination.enabled
    assert not BackupDestinationUpload.objects.exists()
    assert _audited("backup.offsite_push_requested") == 1


def test_the_retire_and_test_control_actions_refuse_an_already_retired_destination(monkeypatch):
    destination = make_destination("rcp-control-retired")
    root, client = super_client("rcp-dest-root")
    probes = []
    monkeypatch.setattr("apps.backup.offsite_client.probe", lambda row, **kwargs: probes.append(row.pk))
    label = "backup.backupdestination"
    assert post_action(client, label, "retire_destinations", [destination.pk]).status_code == 302
    assert _audited("backup.destination_retired") == 1
    again = post_action(client, label, "retire_destinations", [destination.pk])
    assert again.status_code == 302 and _audited("backup.destination_retired") == 1
    tested = post_action(client, label, "test_destinations", [destination.pk])
    assert tested.status_code == 302 and probes == [] and _audited("backup.destination_probed") == 0
    assert BackupDestination.objects.get(pk=destination.pk).retired_at is not None


# ---------------------------------------------------------------- archive notice and keys pages


@pytest.mark.parametrize("status", [s.value for s in BackupArchive.Status])
def test_the_signed_notice_link_opens_the_archive_page_for_a_superadmin_in_every_status(status):
    archive = BackupArchive.objects.create(scope="deployment", object_key=f"backup/{uuid.uuid4()}", status=status,
                                           expires_at=timezone.now() + timedelta(days=1))
    token = signing.dumps({"archive": str(archive.pk)}, salt=operator_notice.SALT)
    url = reverse("admin:backup_backuparchive_notice", args=[token])
    _root, client = super_client(f"rcp-notice-{status}")
    response = client.get(url)
    assert response.status_code == 302
    assert response["Location"] == reverse("admin:backup_backuparchive_change", args=[archive.pk])
    anonymous = Client(HTTP_HOST="localhost").get(url)
    assert anonymous.status_code == 302 and anonymous["Location"].startswith("/control/login/")
    assert BackupArchive.objects.get(pk=archive.pk).status == status


def test_a_forged_or_foreign_salt_notice_token_is_refused_while_a_real_one_opens():
    archive = BackupArchive.objects.create(scope="deployment", object_key=f"backup/{uuid.uuid4()}")
    good = signing.dumps({"archive": str(archive.pk)}, salt=operator_notice.SALT)
    wrong_salt = signing.dumps({"archive": str(archive.pk)}, salt="some.other.salt")
    _root, client = super_client("rcp-notice-forged")
    assert client.get(reverse("admin:backup_backuparchive_notice", args=[good])).status_code == 302
    assert client.get(reverse("admin:backup_backuparchive_notice", args=[wrong_salt])).status_code == 403
    assert client.get(reverse("admin:backup_backuparchive_notice", args=[good + "x"])).status_code == 403


def test_the_keys_page_refuses_an_expired_archive_and_a_bad_drill_interval_and_changes_nothing():
    expired = BackupArchive.objects.create(scope="deployment", object_key=f"backup/{uuid.uuid4()}",
                                           status=BackupArchive.Status.EXPIRED)
    _root, client = super_client("rcp-keys-root")
    keys = reverse("admin:backup_backupkeyfingerprint_keys")
    assert client.get(keys).status_code == 200
    reencrypt = client.post(keys, {"action": "reencrypt", "archive_id": str(expired.pk)})
    assert reencrypt.status_code == 302 and len(_errors(reencrypt)) == 1
    assert client.get(keys).status_code == 200  # rendering the page consumes the queued message
    bad = client.post(keys, {"action": "settings", "restore_drill_interval_days": "9999"})
    assert bad.status_code == 302 and len(_errors(bad)) == 1
    assert client.get(keys).status_code == 200
    assert _audited("backup.settings_updated") == 0 and _audited("backup.reencrypted") == 0
    good = client.post(keys, {"action": "settings", "restore_drill_interval_days": "30"})
    assert good.status_code == 302 and not _errors(good) and _audited("backup.settings_updated") == 1
    assert BackupArchive.objects.get(pk=expired.pk).status == BackupArchive.Status.EXPIRED


# ---------------------------------------------------------------- tenancy of the per-space restore routes


@pytest.mark.parametrize("name", ["admin-space-restore-confirm", "admin-space-restore-abort"])
def test_a_restore_is_addressed_the_same_for_foreign_and_unknown_actors_while_the_superadmin_reaches_it(name):
    home, other = space("rcp-restore-home"), space("rcp-restore-other")
    op = Op.objects.create(makerspace=home, stage=Op.Stage.PREVIEW_READY)
    url, missing = reverse(name, args=[op.pk]), reverse(name, args=[ZERO])
    body = {"confirm_slug": "wrong-slug"}
    for who, user in (("home manager", manager(home, "rcp-home-mgr")), ("foreign manager", manager(other, "rcp-other-mgr"))):
        client = api(user)
        real, none = client.post(url, body, format="json"), client.post(missing, body, format="json")
        assert (real.status_code, none.status_code) == (403, 403), who
        assert real.json() == none.json(), who
    root = api(superadmin("rcp-restore-root"))
    assert root.post(missing, body, format="json").status_code == 404
    home_answer = root.post(url, body, format="json")
    assert home_answer.status_code == (400 if name.endswith("confirm") else 200)  # real op: refused slug / aborted
    stage = Op.objects.get(pk=op.pk).stage
    assert stage == (Op.Stage.PREVIEW_READY if name.endswith("confirm") else Op.Stage.ABORTED)


# ---------------------------------------------------------------- tenancy of the per-space control pages


@pytest.mark.parametrize("page", ["admin:makerspaces_makerspace_backup", "admin:makerspaces_makerspace_keys"])
def test_a_space_control_page_answers_a_foreign_manager_like_an_unknown_space_and_the_superuser_gets_200(page):
    home, other = space("rcp-page-home"), space("rcp-page-other")
    foreign = staff_account(other, "rcp-page-foreign", "space_manager")
    answers = {}
    for name, pk in (("home", home.pk), ("other", other.pk), ("missing", 987654)):
        client = Client(HTTP_HOST="localhost")  # the control gate ends a refused session: sign in for every request
        client.force_login(foreign)
        answers[name] = client.get(reverse(page, args=[pk])).status_code
    assert answers == {"home": 403, "other": 403, "missing": 403}, answers
    _root, root_client = super_client("rcp-page-root")
    assert root_client.get(reverse(page, args=[home.pk])).status_code == 200
    assert root_client.get(reverse(page, args=[987654])).status_code == 403


def test_the_space_restore_control_page_hides_another_spaces_restore_like_an_unknown_one():
    home, other = space("rcp-rpage-home"), space("rcp-rpage-other")
    op = Op.objects.create(makerspace=home, stage=Op.Stage.PREVIEW_READY)
    _root, client = super_client("rcp-rpage-root")
    page = "admin:makerspaces_makerspace_space_restore"
    assert client.get(reverse(page, args=[home.pk, op.pk])).status_code == 200
    assert client.get(reverse(page, args=[other.pk, op.pk])).status_code == 404
    assert client.get(reverse(page, args=[home.pk, ZERO])).status_code == 404
    assert client.post(reverse(page, args=[other.pk, op.pk]), {"action": "abort"}).status_code == 404
    assert Op.objects.get(pk=op.pk).stage == Op.Stage.PREVIEW_READY
