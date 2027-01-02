"""The standard time limits of a console move export fit inside each other (review G2-6), without a database."""

from django.test import override_settings

from apps.data_export.run_limits import run_seconds
from config import settings_recovery, settings_redis
from config.settings_storage import LONGEST_UPLOAD_URL_SECONDS

PRODUCTION = {
    "DATA_EXPORT_DEADLINE_SECONDS": 900,
    "TENANT_MIGRATION_PRESIGN_DRAIN_SECONDS": LONGEST_UPLOAD_URL_SECONDS,
}
LEASE = 2 * 60 * 60


def test_the_run_outlasts_the_wait_and_the_lease_outlasts_the_run():
    with override_settings(**PRODUCTION):
        run = run_seconds("PORTABLE")
        assert run == LONGEST_UPLOAD_URL_SECONDS + 900
        assert run_seconds("REDACTED") == 900  # nothing is frozen for the other exports
    assert run * 2 < LEASE  # time is left to download and to start the switch-over
    assert run < settings_redis.VISIBILITY_TIMEOUT_SECONDS


def test_the_standard_values_are_the_ones_compared():
    assert settings_recovery.TENANT_MIGRATION_GATE_LEASE_SECONDS == LEASE
    assert settings_recovery.DATA_EXPORT_DEADLINE_SECONDS == PRODUCTION["DATA_EXPORT_DEADLINE_SECONDS"]
