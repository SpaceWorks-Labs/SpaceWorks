"""Round 16 shard 01 (decisions 760, 898): the host launch-capability clock (backup) - Ed25519 grant, one-shot journal, expiry.

Every proof pins the module-level ``utc_now`` (the modules read it, not ``timezone.now``) and probes the stored expiry at ``end - 1us``, ``end``, ``end + 1us``:

* ``host_launch_grant.sign_launch_grant``    issued_at is the instant of signing; the grant lives ``min(record expiry, now + lifetime)`` (a sooner capability expiry wins)
* ``host_launch_grant.verify_launch_grant``  ``issued_at <= now`` and ``expires_at > now`` (the issue instant is valid, the expiry instant is not)
* ``host_capability_types.CapabilityRecord.assert_matches``  a fully matching capability expires AT its ``expires_at`` (``expires_at <= now`` refuses)
* ``host_capability_journal.CapabilityJournal.consume``  a refused consume of an EXPIRED armed nonce journals ``invalidated: expired``; a live one stays armed
* ``host_capability_journal.CapabilityJournal.invalidate_expired``  ``expires_at <= now`` invalidates, one microsecond earlier does not
"""
import json
import tempfile
from datetime import timedelta
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

_G, _T, _J = "backup.host_launch_grant", "backup.host_capability_types", "backup.host_capability_journal"
DIGEST, ROLE = "ab" * 32, "backend"
SERVER = {"endpoint": {"host": "db", "port": 5432, "database": "sibling", "tls_identity": "tls"},
          "database_uuid": str(uuid4()), "system_identifier": "123456789"}


def clock(patch, at):
    for name in ("host_capability_types", "host_launch_grant", "host_capability_journal"):
        patch.setattr(import_module("apps.backup." + name), "utc_now", lambda: at)


def record(expires_at):
    from apps.backup.host_capability_types import timestamp_text, validate_record
    return validate_record({"restore_id": str(uuid4()), "sibling_database_name": "sibling", "sibling_database_oid": 77,
                            "server_identity": json.loads(json.dumps(SERVER)), "artifact_sha256": DIGEST,
                            "capture_id": str(uuid4()), "nonce": uuid4().hex + uuid4().hex, "allowed_role": ROLE,
                            "expires_at": timestamp_text(expires_at), "marker_binding": "cd" * 32})


def request_for(rec):
    from apps.backup.host_capability_types import validate_request
    return validate_request({"role": ROLE, "restore_id": rec.restore_id, "sibling_database_name": "sibling",
                             "sibling_database_oid": 77, "server_identity": json.loads(json.dumps(SERVER)),
                             "artifact_sha256": DIGEST, "capture_id": rec.capture_id})


def keys(folder):
    from apps.backup.host_launch_grant import generate_launch_grant_keys
    private, public = folder / "grant.key", folder / "grant.pub"
    generate_launch_grant_keys(private, public)
    return {"private_key_path": private, "public_key_path": public, "require_root_owned": False}


def sign(invoke, case, patch):
    from apps.backup.host_capability_types import timestamp
    end = case.bounds[1]
    with tempfile.TemporaryDirectory() as folder:
        paths = keys(Path(folder))
        for expiry in (end + timedelta(hours=1), end + timedelta(seconds=5)):
            rec = record(expiry)
            clock(patch, end)
            grant = invoke(rec, request_for(rec), lifetime_seconds=15, **paths)["grant"]
            assert timestamp(grant["issued_at"]) == end, case.name
            assert timestamp(grant["expires_at"]) == min(expiry, end + timedelta(seconds=15)), (case.name, expiry)


def verify(invoke, case, patch):
    from apps.backup.host_capability_types import CapabilityError
    from apps.backup.host_launch_grant import sign_launch_grant
    end = case.bounds[1]
    with tempfile.TemporaryDirectory() as folder:
        paths = keys(Path(folder))
        rec = record(end + timedelta(hours=1))
        request = request_for(rec)
        clock(patch, end)
        document = sign_launch_grant(rec, request, **paths)
        expires = end + timedelta(seconds=15)
        for now, ok in ((end - EDGE, False), (end, True), (expires - EDGE, True), (expires, False)):
            try:
                invoke(json.loads(json.dumps(document)), request, public_key_path=paths["public_key_path"],
                       require_root_owned=False, now=now)
                got = True
            except CapabilityError:
                got = False
            assert got is ok, (case.name, now)


def _marker(rec):
    from apps.backup.host_marker import MarkerStage, MarkerState
    operation = NS(restore_id=rec.restore_id, artifact_sha256=DIGEST, capture_id=rec.capture_id)
    database = NS(name="sibling", oid=77, server_identity=json.loads(json.dumps(SERVER)))
    return NS(stage=MarkerStage.BOUND, state=MarkerState.CANDIDATE_HEALTH, operation=operation,
              require_bound_database=lambda: database)


def matches(invoke, case, patch):
    from apps.backup.host_capability_types import CapabilityError
    end = case.bounds[1]
    patch.setattr("apps.backup.host_capability_types.marker_binding", lambda marker: "cd" * 32)
    rec = record(end)
    for now, ok in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        clock(patch, now)
        try:
            invoke(rec, request_for(rec), _marker(rec))
            got = True
        except CapabilityError as error:
            assert "expired" in str(error), (case.name, now, str(error))
            got = False
        assert got is ok, (case.name, now)


def _journal(folder, rec):
    from apps.backup.host_capability_journal import CapabilityJournal
    journal = CapabilityJournal(folder / "journal.jsonl", require_root_owned=False)
    journal.arm(rec)
    return journal


def _events(journal):
    return [json.loads(line)["event"] for line in journal.path.read_text().splitlines()]


def _unbound():
    from apps.backup.host_marker import MarkerError

    def refuse():
        raise MarkerError("not bound")
    return NS(require_bound_database=refuse)


def consume(invoke, case, patch):
    from apps.backup.host_capability_types import CapabilityError
    end = case.bounds[1]
    for now, spent in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        with tempfile.TemporaryDirectory() as folder:
            rec = record(end)
            journal = _journal(Path(folder), rec)
            clock(patch, now)
            try:
                invoke(journal, request_for(rec), _unbound())
            except CapabilityError:
                pass
            assert _events(journal) == (["armed", "invalidated"] if spent else ["armed"]), (case.name, now)


def invalidate(invoke, case, patch):
    end = case.bounds[1]
    for now, count in ((end - EDGE, 0), (end, 1), (end + EDGE, 1)):
        with tempfile.TemporaryDirectory() as folder:
            journal = _journal(Path(folder), record(end))
            assert invoke(journal, now=now) == count, (case.name, now)
            assert _events(journal) == (["armed", "invalidated"] if count else ["armed"]), (case.name, now)


CASES = {
    key(_G, "sign_launch_grant"): callable_case(key(_G, "sign_launch_grant"), sign),
    key(_G, "verify_launch_grant"): callable_case(key(_G, "verify_launch_grant"), verify),
    key(_T, "CapabilityRecord.assert_matches"): callable_case(key(_T, "CapabilityRecord.assert_matches"), matches),
    key(_J, "CapabilityJournal.consume"): callable_case(key(_J, "CapabilityJournal.consume"), consume),
    key(_J, "CapabilityJournal.invalidate_expired"): callable_case(key(_J, "CapabilityJournal.invalidate_expired"), invalidate),
}
