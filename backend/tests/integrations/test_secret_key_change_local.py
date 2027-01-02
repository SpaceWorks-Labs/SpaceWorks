"""After a leak the old SECRET_KEY finds old opt-outs and is accepted for nothing else (persona-fx-backup-r2 F1)."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core import signing
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.events import services_station
from apps.events.checkin_tokens import STATION_COOKIE_SALT
from apps.integrations.messaging.protections import lookup_hashes, recipient_hash
from apps.makerspaces import kiosk_station_services
from apps.makerspaces.station_sessions import read_session, sign_session
from tests.docs.test_people_docs import read
from tests.test_cloud_settings_conditions import import_settings

OLD, NEW = "old-django-key-" + "a" * 40, "new-django-key-" + "b" * 40
PHONE = "+14155550123"


@pytest.fixture
def leaked(settings):
    """What the old key made, and the settings the guide asks for after a leak."""
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = OLD, []
    settings.MESSAGING_RECIPIENT_HASH_KEY, settings.MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS = "", []
    token = uuid4()
    made = {"stored": str(recipient_hash("phone", PHONE)), "token": token}
    for salt in (kiosk_station_services.COOKIE_SALT, STATION_COOKIE_SALT):
        made[salt] = sign_session(public_token=token, version=1, session_id=uuid4(),
                                  expires_at=timezone.now() + timedelta(days=1), salt=salt)
    settings.SECRET_KEY, settings.MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS = NEW, [OLD]
    settings.MESSAGING_RECIPIENT_HASH_KEY = "pinned-" + "c" * 40
    return made


def test_a_number_that_opted_out_under_the_old_key_is_still_found(leaked):
    assert leaked["stored"] in lookup_hashes(recipient_hash("phone", PHONE))


@pytest.mark.parametrize("service, salt", [
    (kiosk_station_services, kiosk_station_services.COOKIE_SALT), (services_station, STATION_COOKIE_SALT)])
def test_a_station_session_of_the_old_key_ends(leaked, settings, service, salt):
    with pytest.raises(PermissionDenied):  # refused before any query: this test has no database
        service.resolve_session(leaked["token"], leaked[salt])
    with pytest.raises(signing.BadSignature):
        read_session(leaked[salt], salt=salt)
    # The overlap of a planned change is the only thing that keeps it.
    settings.SECRET_KEY_FALLBACKS = [OLD]
    assert read_session(leaked[salt], salt=salt)["public_token"] == str(leaked["token"])


def test_the_old_keys_come_from_the_environment():
    # A space after the comma made the second key useless; the same reader serves every list (r3 F1).
    result = import_settings(
        "import config.settings as s; print(s.MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS, s.SECRET_KEY_FALLBACKS, s.ALLOWED_HOSTS)",
        MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS="old, older", SECRET_KEY_FALLBACKS="new,, , old ", ALLOWED_HOSTS="a.org, b.org")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "['old', 'older'] ['new', 'old'] ['a.org', 'b.org']"


def guide(heading):
    return read("docs/how-to/rotate-keys.md").split(f"\n### {heading}\n")[1].split("\n### ")[0].split("\n## ")[0]


def test_the_guide_never_keeps_a_leaked_key_valid():
    leak, planned = guide("After a leak"), guide("A planned change")
    assert "Do not put it in `SECRET_KEY_FALLBACKS`" in leak and "`SECRET_KEY_FALLBACKS`: leave it empty" in leak
    assert "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS" in leak and "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS" in planned
    assert "After 14 days, empty `SECRET_KEY_FALLBACKS`" in planned


def test_the_guide_names_everything_a_new_key_breaks():
    text = guide("What people must do again")
    for words in ("NFC tags and PINs", "Guest passes", "blocked after a bounce", "rebuild_programme_email_digests",
                  "kiosk and check-in station"):
        assert words in text, words
