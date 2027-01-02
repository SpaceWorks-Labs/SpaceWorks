#!/usr/bin/env python3
"""Merge validated archive continuity keys into a root-made copy of the deployment .env.

The backend container only validates the archive's keys and prints them as JSON. Root merges
exactly the pinned continuity names here, so a compromised container cannot author any other
line of the .env (image, host paths, credentials) and never sees the target's secrets.
Usage: merge-continuity.py <current .env> <continuity json> <output, created 0600>.
"""
import json
import os
import re
import sys

# Must equal backend/cloud_contracts/continuity.py CONTINUITY_KEYS, _V4, _V3 and _V2
# (drift-tested). Version 3 adds the STOP-suppression hash key and SECRET_KEY_FALLBACKS, the
# latter as the one comma-separated string .env holds; a version-2 archive (without both) is
# still accepted and leaves the target's own values for the two names in place. Version 4 adds the
# old keys that only find opt-outs, with the same rule for a version-3 archive. Version 5 adds the number
# of the event key in use; for an older archive it is found with key_in_use().
CONTINUITY_KEYS = (
    "SECRET_KEY", "API_CLIENT_ENC_KEY", "PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS",
    "PII_SEARCH_HASH_KEY", "HMAC_SECRET", "PUSH_TOKEN_HMAC_KEY", "CRON_SECRET",
    "AUDIT_MAC_MASTER_KEY", "EVENT_STATION_PIN_PEPPER",
    "ACCOUNT_PII_MASTER_KEY", "ACCOUNT_PII_MASTER_KEY_PREVIOUS",
    "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", "EVENT_REGISTRATION_CREDENTIAL_KEYS",
    "MESSAGING_RECIPIENT_HASH_KEY", "SECRET_KEY_FALLBACKS",
    "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS",
    "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION",
)
CONTINUITY_KEYS_V4 = CONTINUITY_KEYS[:-1]
CONTINUITY_KEYS_V3 = CONTINUITY_KEYS_V4[:-1]
CONTINUITY_KEYS_V2 = CONTINUITY_KEYS_V3[:-2]
# An empty archived hash key means the source never set one (its rows are keyed by the restored
# SECRET_KEY, which every lookup also tries), so the target keeps its own key and its deploy check.
# The number of the event key is kept too when neither the archive nor its keys say one.
KEPT_WHEN_EMPTY = ("MESSAGING_RECIPIENT_HASH_KEY", "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION")
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")
LIMIT = 32768


def unique_object(pairs):
    names = [name for name, _ in pairs]
    if len(names) != len(set(names)):
        raise ValueError("The continuity payload repeats a name.")
    return dict(pairs)


def validated(values):
    if not isinstance(values, dict) or set(values) not in (
            set(CONTINUITY_KEYS), set(CONTINUITY_KEYS_V4), set(CONTINUITY_KEYS_V3), set(CONTINUITY_KEYS_V2)):
        raise ValueError("Continuity names do not match this release.")
    for name, value in values.items():
        # The .env is read as single-quoted dotenv (Compose, and the host readers), never sourced.
        # isprintable() refuses C0/DEL/C1 and U+2028/U+2029, which str.splitlines() breaks on.
        # A backslash is refused: Compose keeps "\\" as two characters, and an older parser
        # ends a quoted value only at a quote not preceded by "\", so a trailing "\" would run
        # the value into the next line. Every generated continuity value is alphanumeric,
        # base64 or {"1":"<base64>"}, so no real install carries either.
        if (not NAME.fullmatch(name) or not isinstance(value, str) or len(value) > LIMIT
                or not value.isprintable() or "\\" in value):
            raise ValueError("A continuity value cannot be written safely.")
    return values


def key_in_use(ring):
    """The highest number of the archived event keys: a new key always gets the next number."""
    try:
        names = json.loads(ring, object_pairs_hook=unique_object)
    except ValueError:
        return ""
    numbers = [name for name in names if name.isascii() and name.isdecimal()] if isinstance(names, dict) else []
    return max(numbers, key=int, default="")


def quoted(value):
    """Single-quote for dotenv; validated() keeps "\\" out, so only "'" needs escaping."""
    return "'" + value.replace("'", "\\'") + "'"


def merge(text, values):
    """Replace continuity assignments in place, append missing ones; keep every other line.

    A name the payload does not carry (an older archive), or an empty KEPT_WHEN_EMPTY value,
    leaves the target's own line untouched.
    """
    version = "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION"
    values = {**values, version: values.get(version) or key_in_use(values["EVENT_REGISTRATION_CREDENTIAL_KEYS"])}
    values = {name: value for name, value in values.items() if value or name not in KEPT_WHEN_EMPTY}
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    remaining = dict(values)
    seen = set()
    for index, line in enumerate(lines):
        match = ASSIGNMENT.match(line)
        if match and match.group(1) in remaining:
            name = match.group(1)
            lines[index] = f"{name}={quoted(remaining.pop(name))}"
            seen.add(name)
        elif match and match.group(1) in seen:
            raise ValueError("The target environment repeats a continuity key.")
    lines.extend(f"{name}={quoted(value)}" for name, value in sorted(remaining.items()))
    return "\n".join(lines) + "\n"


def main(argv):
    current, payload, output = argv
    with open(current, encoding="utf-8", newline="") as handle:
        text = handle.read()
    with open(payload, encoding="utf-8") as handle:
        values = validated(json.load(handle, object_pairs_hook=unique_object))
    merged = merge(text, values)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    with os.fdopen(os.open(output, flags, 0o600), "w", encoding="utf-8", newline="") as handle:
        os.fchmod(handle.fileno(), 0o600)
        handle.write(merged)
        handle.flush()
        os.fsync(handle.fileno())


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, TypeError, UnicodeError):
        sys.exit("Archive continuity cannot be merged safely; the deployment environment is unchanged.")
