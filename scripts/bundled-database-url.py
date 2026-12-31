#!/usr/bin/env python3
"""Derive the bundled runtime URL from one explicit static env file."""

from pathlib import Path
import re
import sys
from urllib.parse import quote


def assignments(path):
    result = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.removeprefix("export ").partition("=")
        key, value = key.strip(), value.strip()
        if not separator or key in result:
            raise RuntimeError("Static environment is malformed or repeats an assignment.")
        result[key] = value
    return result


def unquote(value):
    """Read one raw value exactly as Compose and installer/env-file.sh do (their parity is tested)."""
    quoted = re.fullmatch(r"""(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")\s*(?:#.*)?""", value)
    if quoted and quoted[1] is not None:
        return quoted[1].replace("\\'", "'")
    if value[:1] in {"'", '"'} and not quoted:
        raise RuntimeError("A static environment value has no closing quote.")
    if quoted:
        body = re.sub(r"\\(.)|\$\$", lambda part: _unescaped(part), quoted[2])
        plain = re.sub(r"\\.|\$\$", "", quoted[2])
    else:
        value = value.partition(" #")[0].rstrip()
        body, plain = value.replace("$$", "$"), value.replace("$$", "")
    if "$" in plain:
        raise RuntimeError("A static environment value holds a $ that Compose replaces; write the value in use in single quotes.")
    return body


def _unescaped(part):
    if part[0] == "$$":
        return "$"
    if part[1] in "abcfv0":
        raise RuntimeError("A static environment value uses an escape code; write the value in use in single quotes.")
    return {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "$": "$"}.get(part[1], part[0])


def main(argv):
    if len(argv) != 2:
        raise SystemExit("usage: bundled-database-url.py <static-env>")
    values = assignments(argv[1])
    if "DATABASE_URL" in values or "SPACEWORKS_DB_POINTER_GENERATION" in values:
        raise RuntimeError("Static environment must not contain database pointer fields.")
    if unquote(values.get("SPACEWORKS_DATABASE", "bundled")) == "external":
        # An outside server (Supabase, Neon, RDS...): the pointer starts at its narrow runtime URL.
        runtime_url = unquote(values.get("SPACEWORKS_DATABASE_RUNTIME_URL", ""))
        if not runtime_url.startswith(("postgres://", "postgresql://")) or "'" in runtime_url:
            raise RuntimeError("SPACEWORKS_DATABASE_RUNTIME_URL must be a postgres:// URL.")
        print(runtime_url)
        return
    runtime_user = unquote(values.get("POSTGRES_APP_USER", "spaceworks_app"))
    if runtime_user == unquote(values.get("POSTGRES_USER", "makerspace")):
        # Row-level security binds only a role that owns nothing (lane L8, #128 C-25).
        raise RuntimeError("POSTGRES_APP_USER must differ from the table-owning POSTGRES_USER.")
    user = quote(runtime_user, safe="")
    password = quote(unquote(values["POSTGRES_APP_PASSWORD"]), safe="")
    database = quote(unquote(values.get("POSTGRES_DB", "makerspace_manager")), safe="")
    print(f"postgres://{user}:{password}@db:5432/{database}")


if __name__ == "__main__":
    main(sys.argv)
