"""What a storage provider's error answered. A timeout or a closed connection answered nothing.

botocore's ``ReadTimeoutError`` and ``ConnectionClosedError`` carry ``response=None``, so reading
``exc.response`` from an exception of unknown type crashes. Read it here, or inside ``except ClientError``
(``tests/test_provider_errors.py`` guards this). No code means the file is not known to be missing.
"""


def error_response(exc):
    response = getattr(exc, "response", None)
    return response if isinstance(response, dict) else {}


def error_code(exc):
    return str((error_response(exc).get("Error") or {}).get("Code") or "")


def error_status(exc):
    return (error_response(exc).get("ResponseMetadata") or {}).get("HTTPStatusCode")
