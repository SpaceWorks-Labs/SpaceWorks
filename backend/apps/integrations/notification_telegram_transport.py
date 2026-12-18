"""Bounded Telegram Bot API I/O; upstream bodies never become diagnostics."""
import json
import logging
import re
import socket
import ssl
from urllib import error, request

from django.conf import settings

from .notification_enums import trim_for_channel
from .notification_providers import ProviderResult

logger = logging.getLogger(__name__)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _failure(code, *, retryable=False, ambiguous=False, retry_after=None):
    logger.warning("notification.telegram_request_failed", extra={
        "channel": "telegram", "operation": "request", "error_code": code})
    return ProviderResult(False, retryable=retryable, error_code=code,
                          sanitized_error=code, ambiguous=ambiguous, retry_after=retry_after)


def _response(data, status, *, sending=False):
    if status == 403:
        return _failure("invalid_endpoint"), None
    if status == 429:
        parameters = data.get("parameters", {})
        delay = parameters.get("retry_after") if isinstance(parameters, dict) else None
        delay = min(max(delay, 1), 3600) if type(delay) is int else None
        return _failure("rate_limited", retryable=True, retry_after=delay), None
    if status >= 500:
        return _failure("unavailable", retryable=True, ambiguous=sending), None
    if status >= 400 or data.get("ok") is not True:
        return _failure("provider_error"), None
    result = data.get("result")
    if not isinstance(result, dict):
        return _failure("provider_error"), None
    return ProviderResult(True), result


def call(token, method, payload, *, filename=None, pdf_bytes=None):
    if (method not in {"getMe", "sendMessage", "sendDocument"} or not isinstance(payload, dict)
            or (method == "getMe" and payload)
            or (method == "sendMessage" and set(payload) != {"chat_id", "text"})
            or (method == "sendDocument" and set(payload) != {"chat_id", "caption"})):
        return _failure("provider_error"), None
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9:_-]{1,256}", token):
        return _failure("not_configured"), None
    base = getattr(settings, "TELEGRAM_API_URL", "https://api.telegram.org").rstrip("/")
    try:
        body, content_type = json.dumps(payload).encode(), "application/json"
        if method == "sendDocument":
            from .notification_document_transport import multipart
            body, content_type = multipart(payload, filename=filename, pdf_bytes=pdf_bytes, field="document")
        req = request.Request(f"{base}/bot{token}/{method}",
            data=body, headers={"Content-Type": content_type}, method="POST")
        try:
            open_request = request.build_opener(NoRedirect()).open if method == "sendDocument" else request.urlopen
            with open_request(req, timeout=5) as response:
                raw, status = response.read(65537), response.status
        except error.HTTPError as exc:
            with exc:
                if exc.code == 403:
                    return _failure("invalid_endpoint"), None
                raw, status = exc.read(65537), exc.code
        if len(raw) > 65536:
            if status >= 400:
                return _response({}, status, sending=method != "getMe")
            return _failure("provider_error", retryable=method != "getMe",
                            ambiguous=method != "getMe"), None
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        # Telegram also reports API error codes inside a JSON response.
        code = data.get("error_code")
        if status < 400 and data.get("ok") is False and type(code) is int:
            status = code
        if (method != "getMe" and status < 300 and data.get("ok") is not False
                and (data.get("ok") is not True or not isinstance(data.get("result"), dict))):
            return _failure("timeout", retryable=True, ambiguous=True), None
        return _response(data, status, sending=method != "getMe")
    except (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError):
        return _failure("unavailable", retryable=True), None
    except (TimeoutError, socket.timeout):
        return _failure("timeout", retryable=True, ambiguous=method != "getMe"), None
    except error.URLError as exc:
        timed_out = isinstance(exc.reason, (TimeoutError, socket.timeout))
        connect_failure = (
            isinstance(exc.reason, (socket.gaierror, ConnectionRefusedError))
            or (isinstance(exc.reason, ssl.SSLError)
                and not isinstance(exc.reason, (ssl.SSLEOFError, ssl.SSLZeroReturnError)))
        )
        return _failure("timeout" if timed_out else "unavailable", retryable=True,
                        ambiguous=method != "getMe" and not connect_failure), None
    except Exception:
        return _failure("provider_error", ambiguous=method != "getMe"), None


def send_text(token, chat_id, text):
    # Fixed payload: neither parse_mode nor reply_markup can enter through rendered content.
    result, data = call(token, "sendMessage", {
        "chat_id": chat_id, "text": trim_for_channel("telegram", text),
    })
    if not result.accepted:
        return result
    message_id = data.get("message_id")
    if type(message_id) is not int or message_id <= 0:
        # Telegram may already have accepted the message. Avoid unbounded duplicate retries.
        return _failure("timeout", retryable=True, ambiguous=True)
    return ProviderResult(True, str(message_id))


def send_document(token, chat_id, *, filename, pdf_bytes, caption):
    result, data = call(token, "sendDocument", {"chat_id": chat_id, "caption": str(caption)[:1024]},
                        filename=filename, pdf_bytes=pdf_bytes)
    if not result.accepted:
        return result
    message_id = data.get("message_id")
    if type(message_id) is not int or message_id <= 0:
        return _failure("timeout", retryable=True, ambiguous=True)
    return ProviderResult(True, str(message_id))
