"""Decision 2262: a backup or a move waits at least as long as the longest upload address stays valid."""
import inspect
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings as live

from apps.accounts.saved_details import storage as saved_details
from apps.backup.space_backup_schedule import upload_pause_minutes
from apps.events import certificate_artwork_storage
from apps.events.staged_forms import storage as staged_forms
from apps.events.submissions import storage as submissions
from apps.payments.event_payouts import attachment_storage
from apps.storage_capabilities import direct_uploads, presigning
from apps.storage_capabilities.contracts import CapabilityError
from config import settings_recovery

WRITERS = (saved_details, certificate_artwork_storage, staged_forms, submissions, attachment_storage)


def test_the_longest_address_covers_every_upload_lifetime_setting():
    lifetimes = [live.EVIDENCE_URL_TTL_SECONDS, live.PUBLIC_IMAGE_URL_TTL_SECONDS,
                 live.DIRECT_UPLOAD_URL_TTL_SECONDS, live.LARGE_UPLOAD_URL_TTL_SECONDS]
    assert live.LONGEST_UPLOAD_URL_SECONDS == max(lifetimes)


@pytest.mark.parametrize("debug,value,expected", [
    (False, 0, "longest"), (False, 300, "longest"), (False, 5000, 5000), (True, 0, 0), (True, -5, 0)])
def test_a_drain_is_never_shorter_than_the_longest_address(monkeypatch, debug, value, expected):
    monkeypatch.setattr(settings_recovery, "DEBUG", debug)
    assert settings_recovery._drain_seconds(value) == (
        live.LONGEST_UPLOAD_URL_SECONDS if expected == "longest" else expected)


def test_both_drains_go_through_that_rule_and_default_to_the_longest_address():
    source = inspect.getsource(settings_recovery)
    for name in ("BACKUP_PRESIGN_DRAIN_SECONDS", "TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS"):
        assert f'{name} = _drain_seconds(env.int(\n    "{name}", default=LONGEST_UPLOAD_URL_SECONDS\n))' in source


def test_no_writer_chooses_a_lifetime_of_its_own():
    for writer in WRITERS:
        source = inspect.getsource(writer)
        assert "UPLOAD_URL_TTL_SECONDS" in source, writer.__name__
        assert not re.search(r"(ttl|ExpiresIn)=\d|min\(\d", source), writer.__name__


def test_an_address_that_would_outlive_the_drain_is_never_signed():
    presigning.require_drained_ttl(live.LONGEST_UPLOAD_URL_SECONDS)
    for ttl in (live.LONGEST_UPLOAD_URL_SECONDS + 1, 0, "60"):
        with pytest.raises(CapabilityError):
            presigning.require_drained_ttl(ttl)
        with pytest.raises(CapabilityError), direct_uploads.direct_upload(
                None, backend_client=None, bucket="b", key="k", max_bytes=1, ttl=ttl):
            pytest.fail("the signer ran")


def test_a_submission_address_never_outlives_the_large_upload_lifetime():
    now = datetime.now(UTC)
    asset = SimpleNamespace(upload_not_after=now + timedelta(days=3))
    assert submissions.EventAssetStorage.write_ttl(asset, now=now) == live.LARGE_UPLOAD_URL_TTL_SECONDS


def test_people_are_told_the_longer_of_both_waits_in_whole_minutes(settings):
    settings.BACKUP_PRESIGN_DRAIN_SECONDS, settings.TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS = 900, 901
    assert upload_pause_minutes() == 16
