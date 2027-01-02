"""Settings that choose a key count only in the settings file, and none of them is dropped without a word (review F8).

Older releases took them from the shell or a service file as well. A server on AWS KMS then went on with a new local key.
"""
import re
import shutil
import subprocess
import sys

import pytest

from tests.cloud.installer.clean_environment import FILE_ONLY, KMS_PLACE
from tests.cloud.installer.test_key_backfill import BASH, MASTER, ROOT, SEARCH, URL_SAFE, run

pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")
VALUE = "aws_kms"
SAVED_BY_SETUP = ("ACCOUNT_PII_KEY_BROKER", "ACCOUNT_PII_AWS_KMS_KEY_ID")
UPDATE = "plan_key_backfill\napply_key_backfill\nbackfill_absent_continuity_keys\n"  # setup again runs the same three
OTHERS = 'check_only_stored_keys "$ROOT/.env"\n'  # restore, apply-settings, switch-services, rollback, module changes
LOCAL = f"PII_MASTER_KEY={MASTER}\nPII_SEARCH_HASH_KEY={SEARCH}\n"


def refused(root, text, result):
    assert result.returncode != 0 and text in result.stderr, result.stdout + result.stderr
    assert VALUE not in result.stdout + result.stderr.replace("_KEY_BROKER=aws_kms", "") and "stored-value" not in result.stderr


@pytest.mark.parametrize("steps", [UPDATE, OTHERS], ids=["setup-and-update", "other-scripts"])
@pytest.mark.parametrize("saved", ["", "{name}=\n", "{name}=stored-value\n"], ids=["absent", "empty", "different"])
@pytest.mark.parametrize("name", FILE_ONLY)
def test_a_name_only_in_the_shell_stops_the_run(tmp_path, name, saved, steps):
    original = ("SECRET_KEY=existing\n" + KMS_PLACE.get(name, "") + saved.format(name=name)).encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, steps=steps, **{name: VALUE})
    if name in SAVED_BY_SETUP and not saved and steps == UPDATE:
        assert result.returncode == 0, result.stderr  # forward_installer_environment writes it next
        return
    refused(tmp_path, f": {name}. Only that file counts", result)
    assert (tmp_path / ".env").read_bytes() == original


@pytest.mark.parametrize("steps", [UPDATE, OTHERS], ids=["setup-and-update", "other-scripts"])
def test_the_same_values_in_the_shell_go_on(tmp_path, steps):
    (tmp_path / ".env").write_text("".join(f"{name}='{VALUE}'\n" for name in FILE_ONLY) + LOCAL)
    result = run(tmp_path, steps=steps, **dict.fromkeys(FILE_ONLY, VALUE))
    assert result.returncode == 0, result.stderr


def test_the_word_that_the_app_takes_by_itself_is_no_difference(tmp_path):
    (tmp_path / ".env").write_text(LOCAL)
    same = {"PII_KEY_BROKER": "local", "ACCOUNT_PII_KEY_BROKER": "local"}
    container = "\n".join(f"{name}={value}" for name, value in same.items())
    result = run(tmp_path, steps=OTHERS + "check_container_names\n" + UPDATE, CONTAINER=container, **same)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", FILE_ONLY)
@pytest.mark.parametrize("profile", ["full", "free"])
def test_a_new_server_says_when_to_add_them(tmp_path, name, profile):
    broker = {"PII_KEY_BROKER": "aws_kms"} if name in KMS_PLACE else {}
    result = run(tmp_path, steps="check_recovered_keys\n", SPACEWORKS_DEPLOYMENT_PROFILE=profile, **{name: VALUE}, **broker)
    if name in SAVED_BY_SETUP and profile == "full":
        assert result.returncode == 0, result.stderr
    else:
        refused(tmp_path, "without these settings; afterwards put them into", result)
        assert name in result.stderr


@pytest.mark.parametrize("steps", ["check_container_names\n", UPDATE], ids=["before-the-old-release-starts", "plan"])
@pytest.mark.parametrize("name", FILE_ONLY)
def test_a_name_only_in_the_container_stops_the_run(tmp_path, name, steps):
    original = ("SECRET_KEY=existing\n" + KMS_PLACE.get(name, "") + LOCAL).encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, steps=steps, CONTAINER=f"PATH=/usr/bin\n{name}={VALUE}\r\nLAST=1")
    refused(tmp_path, f": {name}. It came from", result)
    assert "app-id" in result.stderr and (tmp_path / ".env").read_bytes() == original


def test_setup_applies_a_changed_file_and_an_update_never_meets_one(tmp_path):
    """An update refuses settings that were not applied before it compares the container; setup applies them itself."""
    (tmp_path / ".env").write_text(LOCAL + "BACKUP_AGE_RECIPIENT=age1new\n")
    old = "BACKUP_AGE_RECIPIENT=age1old"
    assert run(tmp_path, CONTAINER=old).returncode == 0
    refused(tmp_path, "BACKUP_AGE_RECIPIENT", run(tmp_path, steps="check_container_names\n", CONTAINER=old))
    update = (ROOT / "scripts/update.sh").read_text(encoding="utf-8")
    assert update.index("require_applied_settings") < update.index("  start_installed_release")
    start = (ROOT / "scripts/update-rollback.sh").read_text(encoding="utf-8").partition("start_installed_release() {")[2]
    assert start.index("check_container_names") < start.index("|| return 0") < start.index("up -d")


def test_a_healthy_server_with_nothing_given_goes_on_with_and_without_a_container(tmp_path):
    settings = f"SECRET_KEY=abc$def\nBACKUP_AGE_RECIPIENT=age1$x\nPII_KEY_BROKER=aws_kms\nPII_AWS_KMS_KEY_ID='alias/a'\n{LOCAL}"
    (tmp_path / ".env").write_text(settings + f"ACCOUNT_PII_MASTER_KEY={URL_SAFE}\n")
    names = "PII_KEY_BROKER=aws_kms\nPII_AWS_KMS_KEY_ID=alias/a\nBACKUP_AGE_RECIPIENT=age1\nTENANT_MIGRATION_AGE_RECIPIENT="
    for container in ("", names):
        result = run(tmp_path, proof="not-asked", steps="check_container_names\n" + OTHERS + UPDATE, CONTAINER=container)
        assert (result.returncode, result.stderr) == (0, ""), result.stderr


@pytest.mark.parametrize("saved, proof, name", [
    ("", "2|1|1", "PII"), ("PII_KEY_BROKER=\n", "2|1|1", "PII"), ("PII_KEY_BROKER=local\n", "2|0|0", "PII"),
    ("", "1|1|0", "ACCOUNT_PII"), (LOCAL, "1|1|0", "ACCOUNT_PII"), ("PII_KEY_BROKER=aws_kms\n", "2|1|0", "ACCOUNT_PII")])
def test_no_local_key_is_made_for_a_server_whose_rows_need_kms(tmp_path, saved, proof, name):
    original = ("SECRET_KEY=existing\n" + saved).encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, proof, steps=UPDATE)
    refused(tmp_path, f"does not say {name}_KEY_BROKER=aws_kms", result)
    assert (tmp_path / ".env").read_bytes() == original


def test_kms_rows_stop_nothing_when_the_file_or_the_operator_says_kms(tmp_path):
    (tmp_path / ".env").write_text("PII_KEY_BROKER=aws_kms\nACCOUNT_PII_KEY_BROKER=aws_kms\n")
    assert run(tmp_path, "2|1|0", steps=UPDATE).returncode == 0
    assert "MASTER_KEY=" not in (tmp_path / ".env").read_text()
    (tmp_path / ".env").write_text(LOCAL)  # setup saves the given word right after these steps
    result = run(tmp_path, "1|1|0", steps=UPDATE, ACCOUNT_PII_KEY_BROKER="aws_kms")
    assert result.returncode == 0 and "ACCOUNT_PII_MASTER_KEY" not in (tmp_path / ".env").read_text(), result.stderr


def test_a_database_that_cannot_be_asked(tmp_path):
    silent = "compose() { echo down >&2; return 1; }\n"
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, steps=silent + UPDATE)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == b"SECRET_KEY=existing\n"
    # Only the account key is missing: a stopped server goes on, one whose container points to KMS does not.
    (tmp_path / ".env").write_text(LOCAL)
    refused(tmp_path, "ACCOUNT_PII_KEY_BROKER", run(tmp_path, steps=silent + UPDATE, CONTAINER="ACCOUNT_PII_KEY_BROKER=aws_kms"))
    result = run(tmp_path, steps=silent + UPDATE, CONTAINER="ACCOUNT_PII_KEY_BROKER=local")
    assert result.returncode == 0 and "\nACCOUNT_PII_MASTER_KEY=" in (tmp_path / ".env").read_text(), result.stderr


@pytest.mark.parametrize("space, account, answer", [
    ([], [], "1|1|1"), (["aws_kms"], [], "2|1|1"), (["aws_kms", "local"], ["local"], "0|1|1"),
    (["local"], ["local", "aws_kms"], "0|1|0"), (["aws_kms"], None, "2|1|1")])
def test_the_question_to_the_database_tells_kms_rows_apart(tmp_path, space, account, answer):
    """The real program with invented rows; ``None`` is an old release that has no account keys."""
    def module(name, text):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    module("django/__init__.py", "def setup(): pass\n")
    module("rows.py", """class Rows(list):
    def filter(self, broker_backend): return Rows(row for row in self if row == broker_backend)
    def exclude(self, broker_backend): return Rows(row for row in self if row != broker_backend)
    def exists(self): return bool(self)
""")
    module("apps/__init__.py", "")
    module("apps/encryption/__init__.py", "")
    module("apps/encryption/models.py", f"""from rows import Rows
class MakerspaceEncryptionKey: objects = Rows({space!r})
class SearchKeyGeneration: objects = Rows()
""")
    if account is not None:
        module("apps/encryption/account_models.py", f"from rows import Rows\nclass AccountPiiKey: objects = Rows({account!r})\n")
    program = (ROOT / "scripts/installer/key-backfill-probe.py").read_text(encoding="utf-8")
    result = subprocess.run([sys.executable, "-c", program], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout) == (0, answer + "\n"), result.stderr


@pytest.mark.parametrize("given, steps", [
    ({"ACCOUNT_PII_MASTER_KEY": MASTER}, "backfill_absent_continuity_keys\n"),
    ({"EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION": "2"}, 'check_key_ring_version "$ROOT/.env"\n')])
def test_a_check_that_a_given_key_started_names_that_key_as_the_way_out(tmp_path, given, steps):
    original = b"SECRET_KEY=abc$def\nEVENT_REGISTRATION_CREDENTIAL_KEYS=abc$def\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, steps=steps, **given)
    name = next(iter(given))
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert f"only because you gave {name}." in result.stderr and f"again without {name};" in result.stderr
    assert "The saved setting " in result.stderr and "docs/update-recovery.md" in result.stderr and "abc" not in result.stderr


def test_sudo_passes_the_names_on_so_that_the_root_run_can_refuse_them():
    result = run(ROOT, steps='preserve_installer_environment\nprintf "%s\\n" ",$INSTALLER_PRESERVED_NAMES,"\n',
                 **dict.fromkeys(FILE_ONLY, VALUE))
    assert result.returncode == 0 and all(result.stdout.count(f",{name},") == 1 for name in FILE_ONLY), result.stdout


@pytest.mark.skipif(not shutil.which("sed"), reason="requires sed")
def test_the_commands_of_the_guide_copy_the_value_without_showing_it(tmp_path):
    guide = (ROOT / "docs/update-recovery.md").read_text(encoding="utf-8")
    section = guide.partition("## A setting that only the app has")[2]
    commands = re.search(r"```bash\n(.*?)```", section, re.S)[1].replace("name=PII_KEY_BROKER", "name=SECRET_KEY")
    (tmp_path / ".env").write_bytes(b"A=1\nSECRET_KEY=abc$def-hand\nB=2")
    in_use = "abc-hand/+=&"
    result = run(tmp_path, steps=commands, CONTAINER=f"PATH=/usr/bin\nSECRET_KEY={in_use}\nPII_KEY_BROKER=")
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert (tmp_path / ".env").read_text().split() == ["A=1", "B=2", f"SECRET_KEY='{in_use}'"]
    read = run(tmp_path, steps='[[ "$(env_file_value SECRET_KEY .env)" == "$WANT" ]]\n', WANT=in_use)
    assert read.returncode == 0, read.stderr
    before = (tmp_path / ".env").read_bytes()
    empty = run(tmp_path, steps=commands.replace("SECRET_KEY", "PII_KEY_BROKER"), CONTAINER="PII_KEY_BROKER=")
    assert empty.stdout == "The app has no PII_KEY_BROKER.\n" and (tmp_path / ".env").read_bytes() == before


@pytest.mark.skipif(not shutil.which("sed"), reason="requires sed")
def test_the_guide_reads_the_app_and_keeps_the_first_safety_copy(tmp_path):
    """A leftover `run` container is newer than the app, and a second name was copied over the first safety copy (F12)."""
    section = (ROOT / "docs/update-recovery.md").read_text(encoding="utf-8").partition("## A setting that only the app has")[2]
    commands = re.search(r"```bash\n(.*?)```", section, re.S)[1]
    docker = """docker() {
  if [[ "$1" == ps ]]; then [[ "$*" == *oneoff=False* ]] || echo leftover-run; echo app-id
  elif [[ "${!#}" == app-id ]]; then printf 'PII_KEY_BROKER=aws_kms\\nPII_AWS_KMS_KEY_ID=alias/a\\n'
  else printf 'PII_KEY_BROKER=local\\nPII_AWS_KMS_KEY_ID=other\\n'; fi
}
"""
    original = b"SECRET_KEY=existing\n"
    (tmp_path / ".env").write_bytes(original)
    for name in ("PII_KEY_BROKER", "PII_AWS_KMS_KEY_ID"):
        result = run(tmp_path, steps=docker + commands.replace("name=PII_KEY_BROKER", f"name={name}"))
        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert (tmp_path / ".env").read_text().split() == ["SECRET_KEY=existing", "PII_KEY_BROKER='aws_kms'", "PII_AWS_KMS_KEY_ID='alias/a'"]
    assert (tmp_path / ".env.before-copy").read_bytes() == original


@pytest.mark.parametrize("steps", [UPDATE, OTHERS, "check_recovered_keys\n"], ids=["setup-and-update", "other-scripts", "new-server"])
def test_aws_settings_stop_no_server_without_kms(tmp_path, steps):
    aws = {"AWS_REGION": "eu-west-1", "AWS_DEFAULT_REGION": "eu-west-1", "AWS_ACCESS_KEY_ID": "invented", "AWS_ENDPOINT_URL": "https://s3.example.org"}
    place = {"PII_AWS_KMS_REGION": "eu-west-1", "PII_AWS_KMS_ENDPOINT_URL": "https://kms.example.org"}
    if steps != "check_recovered_keys\n":
        (tmp_path / ".env").write_text(LOCAL + "PII_KEY_BROKER=local\nPII_AWS_KMS_KEY_ID=''\n")
        steps += "check_container_names\n"
    container = "PII_KEY_BROKER=local\n" + "\n".join(f"{name}={value}" for name, value in {**aws, **place}.items())
    result = run(tmp_path, steps=steps, CONTAINER=container, **aws, **place)
    assert result.returncode == 0, result.stderr
    # With AWS KMS the general AWS settings still say nothing about the key.
    (tmp_path / ".env").write_text("PII_KEY_BROKER=aws_kms\nPII_AWS_KMS_KEY_ID=alias/a\nACCOUNT_PII_KEY_BROKER=aws_kms\n")
    result = run(tmp_path, steps=UPDATE + "check_container_names\n", CONTAINER="\n".join(f"{name}={value}" for name, value in aws.items()), **aws)
    assert result.returncode == 0, result.stderr


def test_a_container_on_kms_names_its_region_together_with_its_broker(tmp_path):
    (tmp_path / ".env").write_text(LOCAL)
    result = run(tmp_path, steps=UPDATE, CONTAINER="PII_AWS_KMS_REGION=eu-west-1\nPII_KEY_BROKER=aws_kms\nPII_AWS_KMS_KEY_ID=alias/a")
    refused(tmp_path, ": PII_AWS_KMS_REGION, PII_KEY_BROKER, PII_AWS_KMS_KEY_ID. It came from", result)
    assert "eu-west-1" not in result.stderr


@pytest.mark.parametrize("files, layer, shown", [
    (["apply-settings.sh", "spaceworks-compose.sh"], "", 'bash "$ROOT/scripts/apply-settings.sh"'),
    (["spaceworks-compose.sh"], "", 'env MAKERSPACE_BACKEND_IMAGE=example/backend MAKERSPACE_IMAGE_TAG=0.9.3 bash "$ROOT/scripts/init-host-orchestration.sh"'
     ' && bash "$ROOT/scripts/spaceworks-compose.sh" bundled up -d'),
    (["spaceworks-compose.sh"], "tls", 'env MAKERSPACE_BACKEND_IMAGE=example/backend MAKERSPACE_IMAGE_TAG=0.9.3 bash "$ROOT/scripts/init-host-orchestration.sh"'
     ' && env SPACEWORKS_COMPOSE_LAYER=tls bash "$ROOT/scripts/spaceworks-compose.sh" bundled up -d'),
    ([], "", 'env MAKERSPACE_IMAGE_TAG=0.9.3 docker compose --env-file "$ROOT/.env" -f "$ROOT/docker-compose.prod.yml" up -d'),
], ids=["1.0.0", "0.9.x", "0.9.x-layer-in-the-shell", "before-the-host-scripts"])
def test_the_container_message_names_commands_that_this_release_has(tmp_path, files, layer, shown):
    """Releases 0.9.x have no apply-settings.sh (F10)."""
    (tmp_path / "scripts").mkdir()
    for name in files:
        (tmp_path / "scripts" / name).touch()
    (tmp_path / ".spaceworks-version").write_text("0.9.3\n")
    (tmp_path / ".env").write_text("BACKUP_AGE_RECIPIENT=age1new\n")
    result = run(tmp_path, steps="id() { echo 1000; }\ncheck_container_names\n", CONTAINER="BACKUP_AGE_RECIPIENT=age1old",
                 MAKERSPACE_BACKEND_IMAGE="example/backend", SPACEWORKS_COMPOSE_LAYER=layer)
    assert result.returncode != 0 and "age1" not in result.stderr
    assert result.stderr.splitlines()[-1].strip() == shown.replace('"$ROOT', tmp_path.as_posix()).replace('"', "")
