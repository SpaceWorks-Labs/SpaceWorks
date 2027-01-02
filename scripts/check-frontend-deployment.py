#!/usr/bin/env python3
"""Verify the revision served by a hosted frontend from a POSIX deploy runner."""

import argparse
import http.client
import json
import re
import secrets
import signal
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


MAX_BYTES = 1024
ATTEMPTS = 24
REQUEST_TIMEOUT = 8
RETRY_DELAY = 10


class RefuseRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def metadata_endpoint(value):
    if not value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
        raise ValueError("invalid_url")
    parts = urlsplit(value)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or any(char in value for char in "?#\\") or parts.port == 0
            or parts.netloc.endswith(":")):
        raise ValueError("invalid_url")
    path = parts.path.rstrip("/") + "/.well-known/spaceworks-deployment.json"
    return urlunsplit(("https", parts.netloc, path, "", ""))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _expire_request(_signum, _frame):
    raise TimeoutError


def _check_response(response, expected_revision):
    if response.status != 200:
        return "unexpected_status"
    if response.headers.get_content_type() != "application/json":
        return "invalid_content_type"
    lengths = response.headers.get_all("Content-Length", [])
    if lengths and (len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0])
                    or int(lengths[0]) > MAX_BYTES):
        return "invalid_metadata_length"
    body = response.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        return "invalid_metadata_length"
    metadata = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(metadata, dict) or metadata.keys() != {"revision"}:
        return "invalid_metadata"
    if metadata["revision"] != expected_revision:
        return "revision_mismatch"
    return None


def check_once(opener, endpoint, expected_revision):
    request = Request(endpoint + "?verification=" + secrets.token_hex(16), headers={
        "Accept": "application/json", "Cache-Control": "no-cache, no-store", "Pragma": "no-cache",
    })
    previous_handler = signal.signal(signal.SIGALRM, _expire_request)
    # A peer could keep each individual read below its socket timeout by slowly streaming bytes.
    signal.setitimer(signal.ITIMER_REAL, REQUEST_TIMEOUT)
    try:
        with opener.open(request, timeout=REQUEST_TIMEOUT) as response:
            return _check_response(response, expected_revision)
    except HTTPError as exc:
        exc.close()
        return "unexpected_status"
    except (OSError, http.client.HTTPException, RecursionError, ValueError):
        return "request_or_metadata_invalid"
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-revision", required=True)
    parser.add_argument("--url", required=True)
    args = parser.parse_args(argv)
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", args.expected_revision):
            raise ValueError("invalid_revision")
        endpoint = metadata_endpoint(args.url)
    except ValueError:
        print("Frontend verification failed (invalid_configuration).")
        return 1
    if not hasattr(signal, "setitimer"):
        print("Frontend verification requires a POSIX deploy runner.")
        return 1
    opener = build_opener(ProxyHandler({}), RefuseRedirects())
    for attempt in range(1, ATTEMPTS + 1):
        problem = check_once(opener, endpoint, args.expected_revision)
        if problem is None:
            print("Frontend deployment verified at the released revision.")
            return 0
        print(f"Frontend verification attempt {attempt}/{ATTEMPTS} ({problem}).", flush=True)
        if attempt < ATTEMPTS:
            time.sleep(RETRY_DELAY)
    print("Frontend verification failed (retry_budget_exhausted).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
