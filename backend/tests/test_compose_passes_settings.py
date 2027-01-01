"""A setting the backend reads must reach the containers, or be listed with the reason it does not.

`TENANT_MIGRATION_AGE_*` were read by the restore code, documented, and named by no compose file, so
restoring one space could not work on any standard install however the operator set them.
"""

from pathlib import Path

import pytest
import yaml

from tests.compose_settings_not_passed import NOT_PASSED, OPERATOR_CHOICE_NOT_YET_PASSED, reviewed
from tests.test_env_surface_drift import _names_the_backend_reads

ROOT = Path(__file__).resolve().parents[2]
RESTORE_SETTINGS = {"TENANT_MIGRATION_AGE_RECIPIENT", "TENANT_MIGRATION_AGE_IDENTITY_FILE"}
KEY_FOLDER = "/run/spaceworks-restore-key"
# The containers that decrypt archives, per standalone compose file.
OPENS_ARCHIVES = {
    "docker-compose.yml": {"backend", "worker"},
    "docker-compose.prod.yml": {"backend", "worker"},
    "docker-compose.cloud.yml": {"backend", "cron"},
    "docker-compose.managed.yml": {"backend", "worker"},
    "docker-compose.managed-brokerless.yml": {"backend", "worker"},
    "docker-compose.free.yml": {"backend"},
}


class ComposeLoader(yaml.SafeLoader):
    pass


def _plain(loader, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_sequence(node, deep=True) if isinstance(node, yaml.SequenceNode) else None


for tag in ("!reset", "!override"):
    ComposeLoader.add_constructor(tag, _plain)


def services(name):
    return yaml.load((ROOT / name).read_text(encoding="utf-8"), Loader=ComposeLoader)["services"]


def key_mounts(name):
    return {
        service: [volume for volume in body.get("volumes") or () if KEY_FOLDER in str(volume)]
        for service, body in services(name).items()
    }


def test_every_setting_the_backend_reads_is_passed_or_reviewed():
    passed = set()
    for name in ("docker-compose.prod.yml", *(path.relative_to(ROOT).as_posix()
                                              for path in (ROOT / "docker").glob("compose.*.yml"))):
        for body in services(name).values():
            passed |= set(body.get("environment") or {})
    reads = _names_the_backend_reads()
    missing = sorted(name for name in reads - passed if not reviewed(name))
    assert not missing, (
        f"The backend reads {missing}, but docker-compose.prod.yml never passes them on, so an operator who sets "
        "them changes nothing. Add them to every compose file, or to compose_settings_not_passed.py with the reason."
    )
    assert not NOT_PASSED & passed, f"now passed, remove from the list: {sorted(NOT_PASSED & passed)}"
    assert not NOT_PASSED - reads, f"no longer read, remove from the list: {sorted(NOT_PASSED - reads)}"


# Passed on for the operator, with the backend's own default. None: it depends on the deployment.
OPERATOR_CHOICES = {
    "ADMIN_SITE_NAME": "Space Works", "ANTHIAS_ALLOW_PRIVATE_HOSTS": None, "API_CLIENT_AUTH_REQUIRED": "False",
    "APICLIENT_REQUIRE_NONCE": "False", "DATA_EXPORT_CONCEAL_FORBIDDEN": "False", "DEVICE_ATTESTATION_APPS": "{}",
    "DEVICE_APPLE_ATTESTATION_VERIFY_URL": "", "DEVICE_APPLE_ATTESTATION_VERIFY_TOKEN": "",
    "DEVICE_ANDROID_ATTESTATION_VERIFY_URL": "", "DEVICE_ANDROID_ATTESTATION_VERIFY_TOKEN": "", "GITHUB_API_TOKEN": "",
    "GRAFANA_ALLOW_PRIVATE_HOSTS": "False", "HMAC_CLIENT_ID": "", "HMAC_SECRET": "",
    "HMAC_PROTECTED_PATH_PREFIXES": "/api/public/,/api/v1/public/", "HOSTING_APPLICATIONS_OPEN": "True",
    "HOSTING_REQUEST_RESUBMIT_ENABLED": "True", "LOG_JSON": "True", "LOG_LEVEL": "INFO", "OAUTH_OIDC_RSA_PRIVATE_KEY": "",
    "OTP_SMS_DAILY_CAP": "200", "OUTBOUND_BLOCKED_NETWORKS": "", "PUBLIC_INVENTORY_SORT_VISIBLE_ONLY": "False",
    "PUBLIC_SPACE_REQUESTS_ENABLED": "False", "PUBLISHABLE_KEY_ROTATION_GRACE_HOURS": "72", "REDIS_KEY_PREFIX": "", "SPACE_RESTORE_VERIFY_ROW_CONTENT": "False",
    "STRIPE_CONNECT_REDIRECT_URI": "", "TELEGRAM_API_URL": "https://api.telegram.org", "TOMBSTONED_APPS": "",
}


@pytest.mark.parametrize("manifest", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml"])
def test_the_app_knows_the_folder_the_owner_keeps_the_keys_in(manifest):
    folder = "${SPACEWORKS_OPS_HOST_DIR:-/var/lib/spaceworks/ops}"
    assert services(manifest)["backend"]["environment"]["SPACEWORKS_OPS_HOST_DIR"] == folder


def test_no_setting_an_operator_may_want_is_left_out():
    assert not OPERATOR_CHOICE_NOT_YET_PASSED.split()


@pytest.mark.parametrize("manifest", sorted(set(OPENS_ARCHIVES) - {"docker-compose.free.yml"}))
def test_every_container_that_runs_the_backend_gets_the_operators_choices(manifest):
    runs = {name: body.get("environment") or {} for name, body in services(manifest).items()
            if "--role" in (body.get("command") or ())}
    assert {"backend"} < set(runs) and {"migrate", "release"} & set(runs), manifest
    for service, environment in runs.items():
        for name, default in OPERATOR_CHOICES.items():
            if default is None:
                default = "False" if environment.get("SPACEWORKS_DEPLOYMENT_MODE") == "managed" else "True"
            # An empty OTP_SMS_DAILY_CAP means "no cap", so only a missing one takes the default.
            mark = "-" if name == "OTP_SMS_DAILY_CAP" else ":-"
            assert environment.get(name) == "${" + name + mark + default + "}", (manifest, service, name)


def test_every_standalone_compose_file_is_covered_here():
    layers = {"docker-compose.dev.yml", "docker-compose.scanner.yml", "docker-compose.override.yml"}
    assert {path.name for path in ROOT.glob("docker-compose*.yml")} - layers == set(OPENS_ARCHIVES)


@pytest.mark.parametrize("manifest", sorted(OPENS_ARCHIVES))
def test_restore_key_settings_and_file_reach_the_containers_that_open_archives(manifest):
    found = services(manifest)
    for service in OPENS_ARCHIVES[manifest]:
        environment = found[service].get("environment") or {}
        if "env_file" in found[service]:  # the free profile hands the whole protected file over
            continue
        for name in RESTORE_SETTINGS:
            assert environment.get(name) == "${" + name + ":-}", (manifest, service, name)


@pytest.mark.parametrize("manifest", [*sorted(OPENS_ARCHIVES), "docker/compose.no-redis.yml"])
def test_only_the_containers_that_open_archives_get_the_private_file_and_only_to_read(manifest):
    mounts = key_mounts(manifest)
    assert {service for service, found in mounts.items() if found} == OPENS_ARCHIVES.get(manifest, {"beat"})
    for found in mounts.values():
        assert all(str(volume).endswith(f":{KEY_FOLDER}:ro") for volume in found), (manifest, found)
