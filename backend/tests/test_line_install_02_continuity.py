"""line-install-02-r6 F1: every continuity value merge-continuity.py accepts reads back unchanged.

The merged .env is read by Compose (the deployment's real consumer) and by the repository's own
readers: scripts/bundled-database-url.py (Python, str.splitlines) and the sed readers
deployment_value, outside_value and installer_env_value. Each value must come back identical and
must never add an assignment of another name.
"""
import base64
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
if os.name == "nt" and (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe").is_file():
    BASH = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MERGE = load("scripts/installer/merge-continuity.py", "merge_continuity")
KEYS = MERGE.CONTINUITY_KEYS
SENTINEL = "MAKERSPACE_BACKEND_IMAGE='ghcr.io/spaceworks/backend:1.0.0'"
TARGET = f"# deployment\nDEBUG=0\n{SENTINEL}\nSECRET_KEY='old'\n"

# What the installers actually generate (setup-question-input.sh rand_key/fernet_key,
# setup-write-environment.sh continuity_key_value, cloud_setup/secrets.py), plus an unset key.
GENERATED = (
    "Ab3" * 16 + "Zz",
    base64.urlsafe_b64encode(bytes(range(200, 232))).decode(),
    base64.b64encode(bytes(range(250, 256)) + bytes(26)).decode(),
    base64.urlsafe_b64encode(bytes(range(48))).decode(),
    json.dumps({"1": base64.b64encode(bytes(range(224, 256))).decode()}, separators=(",", ":")),
    "",
)
# Anything else validated() admits: Django-style punctuation, quotes, comment and interpolation
# characters, edge spaces and non-ASCII text.
PUNCTUATION = (
    "a$b'c\"e(f)g;h`i #j", "x'", "'", "''", "'x", "$HOME ${X} $(id)", " lead trail ", "#start",
    "a=b\"c", "\"q\"", "\u00e9\u6f22", "!@#$%^&*(-_=+)", "MAKERSPACE_BACKEND_IMAGE=attacker/img #",
)


def payloads(values):
    """Spread the values over every continuity name, len(KEYS) at a time (the merge needs every name)."""
    for start in range(0, len(values), len(KEYS)):
        chunk = values[start:start + len(KEYS)]
        yield {key: chunk[index] if index < len(chunk) else "pad" for index, key in enumerate(KEYS)}


def merged(payload):
    return MERGE.merge(TARGET, MERGE.validated(dict(payload)))


class EveryAllowedValueIsAccepted(unittest.TestCase):
    def test_generated_and_punctuated_values_pass_validation(self):
        for value in GENERATED + PUNCTUATION:
            with self.subTest(value=value):
                MERGE.validated({**{key: "pad" for key in KEYS}, "SECRET_KEY": value})

    def test_every_installer_generator_yields_an_accepted_value(self):
        # A real install must never be refused: run the generators and validate what they make.
        names = ("PUSH_TOKEN_HMAC_KEY", "ACCOUNT_PII_MASTER_KEY", "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY",
                 "EVENT_REGISTRATION_CREDENTIAL_KEYS")
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            from cloud_setup import secrets
        made = [secrets.generate_extra(name) for name in names * 20]
        made += [base64.urlsafe_b64encode(os.urandom(size)).decode("ascii") for size in (32, 48, 64) * 20]
        if BASH:
            script = (
                'source "$SCRIPTS/setup-question-input.sh"; source "$SCRIPTS/setup-write-environment.sh"; '
                'for _ in $(seq 20); do printf "%s\\0" "$(rand_key 50)" "$(rand_key 64)" "$(fernet_key)"; '
                'for name in "$@"; do printf "%s\\0" "$(continuity_key_value "$name")"; done; done')
            result = subprocess.run([BASH, "--noprofile", "--norc", "-c", script, "generators", *names],
                                    env={**os.environ, "SCRIPTS": (ROOT / "scripts").as_posix()},
                                    stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
            shell = result.stdout.decode("ascii").split("\0")[:-1]
            self.assertEqual(len(shell), 20 * 7)
            made += shell
        for value in made:
            with self.subTest(value=value):
                self.assertTrue(value)
                MERGE.validated({**{key: "pad" for key in KEYS}, "SECRET_KEY": value})


class BundledDatabaseUrlReader(unittest.TestCase):
    def test_every_allowed_value_round_trips_and_adds_no_assignment(self):
        reader = load("scripts/bundled-database-url.py", "bundled_database_url")
        for payload in payloads(GENERATED + PUNCTUATION):
            with tempfile.TemporaryDirectory() as directory, self.subTest(payload=payload["SECRET_KEY"]):
                path = Path(directory) / ".env"
                path.write_bytes(merged(payload).encode("utf-8"))
                values = reader.assignments(path)
                self.assertEqual(set(values), {"DEBUG", "MAKERSPACE_BACKEND_IMAGE", *KEYS})
                self.assertEqual(reader.unquote(values["MAKERSPACE_BACKEND_IMAGE"]), "ghcr.io/spaceworks/backend:1.0.0")
                self.assertEqual({key: reader.unquote(values[key]) for key in KEYS}, payload)


@unittest.skipUnless(BASH, "requires Bash")
class HostShellReaders(unittest.TestCase):
    SCRIPT = r"""
        set -euo pipefail
        ROOT="$PWD"; STATIC_ENV="$PWD/.env"
        source "$SCRIPTS/compose-deployment.sh"
        source "$SCRIPTS/installer/host-paths.sh"
        source "$SCRIPTS/installer/outside-checks.sh"
        for name; do
          printf '%s\0' "$(deployment_value "$name")" "$(installer_env_value "$name")" "$(outside_value "$name")"
        done
    """

    def read(self, payload):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / ".env").write_bytes(merged(payload).encode("utf-8"))
            names = ("MAKERSPACE_BACKEND_IMAGE", *KEYS)
            result = subprocess.run(
                [BASH, "--noprofile", "--norc", "-c", self.SCRIPT, "reader", *names], cwd=directory,
                env={**os.environ, "SCRIPTS": (ROOT / "scripts").as_posix(), "LC_ALL": "C.UTF-8"},
                stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        fields = result.stdout.decode("utf-8").split("\0")[:-1]
        return {name: tuple(fields[3 * index:3 * index + 3]) for index, name in enumerate(names)}

    def test_no_allowed_value_changes_another_assignment(self):
        for payload in payloads(GENERATED + PUNCTUATION):
            with self.subTest(payload=payload["SECRET_KEY"]):
                self.assertEqual(self.read(payload)["MAKERSPACE_BACKEND_IMAGE"],
                                 ("ghcr.io/spaceworks/backend:1.0.0",) * 3)

    def test_outside_value_round_trips_every_allowed_value(self):
        # outside_value undoes the single-quote escaping, like Compose. deployment_value under it
        # also strips one pair of double quotes, so a value wrapped in "..." is left out here
        # (no continuity key is read through outside_value; see the r6 response, lead L1).
        values = tuple(value for value in GENERATED + PUNCTUATION
                       if not (len(value) >= 2 and value[0] == value[-1] == '"'))
        for payload in payloads(values):
            with self.subTest(payload=payload["SECRET_KEY"]):
                read = self.read(payload)
                self.assertEqual({key: read[key][2] for key in KEYS}, payload)

    def test_quote_stripping_readers_round_trip_every_generated_value(self):
        # deployment_value and installer_env_value strip one layer of quotes and do not unescape;
        # the continuity values they read (key-backfill.sh, setup-state.sh) are generated ones.
        for payload in payloads(GENERATED):
            read = self.read(payload)
            for key in KEYS:
                with self.subTest(key=key):
                    self.assertEqual(read[key][:2], (payload[key], payload[key]))


def compose_command():
    for command in (["docker", "compose"], ["docker-compose"]):
        if shutil.which(command[0]):
            try:
                if subprocess.run([*command, "version"], capture_output=True, timeout=30).returncode == 0:
                    return command
            except (OSError, subprocess.SubprocessError):
                continue
    return None


COMPOSE = compose_command()


@unittest.skipUnless(COMPOSE, "requires the Docker Compose CLI (config only; no daemon is contacted)")
class ComposeReader(unittest.TestCase):
    def test_every_allowed_value_round_trips_through_compose_interpolation(self):
        names = ("MAKERSPACE_BACKEND_IMAGE", *KEYS)
        environment = "".join(f"      {name}: ${{{name}}}\n" for name in names)
        for payload in payloads(GENERATED + PUNCTUATION):
            with tempfile.TemporaryDirectory() as directory, self.subTest(payload=payload["SECRET_KEY"]):
                folder = Path(directory)
                (folder / "probe.env").write_bytes(merged(payload).encode("utf-8"))
                (folder / "compose.yml").write_text(
                    f"services:\n  probe:\n    image: busybox\n    environment:\n{environment}", encoding="utf-8")
                result = subprocess.run(
                    [*COMPOSE, "-p", "continuityprobe", "--env-file", str(folder / "probe.env"),
                     "-f", str(folder / "compose.yml"), "config", "--format", "json"],
                    cwd=folder, capture_output=True, timeout=60,
                    # A variable already in the process environment would override the env file.
                    env={name: value for name, value in os.environ.items() if name not in names})
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                rendered = json.loads(result.stdout.decode("utf-8"))["services"]["probe"]["environment"]
                # config re-escapes a literal "$" as "$$" so its own output stays uninterpolated.
                read = {name: value.replace("$$", "$") for name, value in rendered.items()}
                self.assertEqual(read["MAKERSPACE_BACKEND_IMAGE"], "ghcr.io/spaceworks/backend:1.0.0")
                self.assertEqual({key: read[key] for key in KEYS}, payload)


if __name__ == "__main__":
    unittest.main()
