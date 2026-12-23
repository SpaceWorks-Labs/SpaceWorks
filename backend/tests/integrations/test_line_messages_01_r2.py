"""line-messages-01-r2: STOP suppression survives a SECRET_KEY rotation, its deploy check,
and the bounded email-outbox scan."""
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from apps.integrations.messaging.checks import check_recipient_hash_key
from apps.integrations.messaging.protections import lookup_hashes, recipient_hash, suppressed
from apps.integrations.messaging.stops import process_stop


def test_recipient_hash_also_carries_the_secret_key_and_every_fallback(settings):
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "old-django-key", []
    old = recipient_hash("phone", "+14155550121")

    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "new-django-key", ["old-django-key"]
    current = recipient_hash("phone", "+14155550121")
    assert current != old
    assert old in lookup_hashes(current)


def test_pinned_key_hashes_new_rows_and_still_finds_secret_key_rows(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "django-key", []
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    legacy = recipient_hash("phone", "+14155550121")
    settings.MESSAGING_RECIPIENT_HASH_KEY = "pinned-key"
    pinned = recipient_hash("phone", "+14155550121")
    assert pinned != legacy and lookup_hashes(pinned) == [pinned, legacy]


def test_lookup_of_a_plain_stored_hash_is_only_that_hash():
    assert lookup_hashes("abc") == ["abc"]


@pytest.mark.parametrize("debug,key,errors", [(False, "", 1), (False, "pinned", 0), (True, "", 0)])
def test_deploy_check_requires_the_pinned_key_in_production(settings, debug, key, errors):
    settings.DEBUG, settings.MESSAGING_RECIPIENT_HASH_KEY = debug, key
    issues = check_recipient_hash_key()
    assert len(issues) == errors
    assert all(issue.id == "integrations.E001" for issue in issues)


@pytest.mark.django_db
def test_stop_recorded_under_the_old_key_survives_rotation_with_no_pinned_key(settings):
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "old-django-key", []
    phone = "+14155550121"
    process_stop(SimpleNamespace(channel="sms", sender_key="rotating-sender",
                                 payload={"stop": True, "phone_hash": recipient_hash("phone", phone)}))

    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "new-django-key", ["old-django-key"]
    assert suppressed("sms", "rotating-sender", recipient_hash("phone", phone))
    settings.SECRET_KEY_FALLBACKS = []
    assert not suppressed("sms", "rotating-sender", recipient_hash("phone", phone))


@pytest.mark.django_db
def test_flush_stops_after_the_scan_bound_when_every_row_is_refused(settings, monkeypatch):
    from apps.integrations.models import EmailLog
    from apps.integrations.services import EmailRetryError

    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    EmailLog.objects.bulk_create([EmailLog(to_email="r@example.test", subject="S", text_body="Stored",
                                           status="failed") for _ in range(500)])
    visits = []

    def refuse(actor, log):
        visits.append(log.pk)
        raise EmailRetryError("refused")

    monkeypatch.setattr("apps.integrations.management.commands.flush_email_outbox.retry_email_log", refuse)
    stdout = StringIO()
    call_command("flush_email_outbox", limit=1, stdout=stdout)
    assert len(visits) == 20
    assert stdout.getvalue().strip() == "retried 0, skipped 20, scan bound 20 reached"
