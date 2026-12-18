"""Bounded Graph requests; provider bodies and exceptions never become diagnostics."""
import logging
import re
from dataclasses import replace
from functools import partial

import requests
from django.conf import settings
from django.db import DatabaseError

from .messaging.legacy_probe import assert_before_cutoff
from .notification_providers import ProviderResult
from .notification_wa_dispatch import submit_message, track_message_dispatch

logger = logging.getLogger(__name__)
ID = re.compile(r"[0-9]{1,64}\Z", re.ASCII)
INVALID_MEDIA_ID = "invalid_media_id"
PHONE = re.compile(r"\+[1-9][0-9]{6,14}\Z", re.ASCII)
REQUIRED = ("app_id", "app_secret", "business_account_id", "phone_number_id",
            "access_token", "webhook_verify_token")


def credentials(configuration):
    """Load and decrypt the stored token locally, without provider I/O."""
    try:
        from .notification_sender import effective_credentials
        values = effective_credentials(configuration)
        if not isinstance(values, dict):
            return {}
        if any(not isinstance(values.get(k), str) or not values[k]
               or len(values[k]) > 8000 or any(ord(c) < 32 for c in values[k]) for k in REQUIRED):
            return {}
        if any(not ID.fullmatch(values[k]) for k in ("app_id", "business_account_id", "phone_number_id")):
            return {}
        if not values["access_token"].isascii() or any(c.isspace() for c in values["access_token"]):
            return {}
        return values
    except DatabaseError:
        raise
    except Exception:
        return {}


def failure(code, *, retryable=False, ambiguous=False, retry_after=None, dispatched=False):
    return ProviderResult(False, error_code=code, sanitized_error=code,
                          retryable=retryable, ambiguous=ambiguous, retry_after=retry_after, dispatched=dispatched)


def error_result(status, payload, retry_after=None):
    error = payload.get("error", {}) if isinstance(payload, dict) else {}
    code = error.get("code") if isinstance(error, dict) else None
    code = code if type(code) is int else None
    if status == 429 or code in {4, 17, 32, 613, 80007, 130429, 131048, 131056}:
        return failure("rate_limited", retryable=True, retry_after=retry_after)
    if status >= 500 or code in {1, 2, 131000, 131016}:
        return failure("unavailable", retryable=True, retry_after=retry_after)
    if code in {131047, 132000, 132001, 132005, 132007, 132012, 132015, 132016}:
        return failure("template_required")
    if code in {131021, 131026, 131030}:
        return failure("invalid_endpoint")
    if code == 131050:
        return failure("blocked")
    if code in {190, 10, 200, 131005}:
        return failure("not_configured")
    return failure("provider_error")


def graph(configuration, method, resource, *, payload=None, params=None, files=None, form=None, cutoff=None):
    assert_before_cutoff(cutoff)
    values = credentials(configuration)
    version = getattr(settings, "WHATSAPP_META_GRAPH_VERSION", "v25.0")
    if (not values or not isinstance(version, str) or not re.fullmatch(r"v[0-9]{1,3}\.0", version)
            or not re.fullmatch(r"[0-9]{1,64}/(?:messages|message_templates|media)", resource)):
        return failure("not_configured"), None
    url = f"https://graph.facebook.com/{version}/{resource}"
    arguments = {"headers": {"Authorization": f"Bearer {values['access_token']}"},
                 "json": payload, "params": params, "files": files, "data": form}
    request = partial(requests.request, method, url, timeout=(5, 15), allow_redirects=False, **arguments)
    with track_message_dispatch() as dispatch:
        message_post = method == "POST" and resource.endswith("/messages")
        return _graph_request(configuration, method, resource, cutoff, request, message_post, dispatch)


def _graph_request(configuration, method, resource, cutoff, request, message_post, dispatch):
    try:
        assert_before_cutoff(cutoff)
        response = submit_message(request, cutoff=cutoff) if message_post else request()
    except requests.Timeout:
        result = failure("timeout", retryable=True, ambiguous=method == "POST")
    except requests.RequestException:
        # A broken connection after POST may have reached Meta. Bound the retry budget.
        result = failure("unavailable", retryable=True, ambiguous=method == "POST")
    else:
        try:
            data = response.json()
        except (ValueError, TypeError):
            data = None
        if 200 <= response.status_code < 300:
            media = resource.endswith("/media")
            malformed = not isinstance(data, dict)
            if not malformed and "error" not in data:
                media_id = data.get("id")
                if not media or (isinstance(media_id, str) and ID.fullmatch(media_id)):
                    return ProviderResult(True, dispatched=dispatch.dispatched), data
                malformed = True
            if malformed:
                code = INVALID_MEDIA_ID if media else "provider_error"
                logger.warning("notification.meta_request_failed", extra={
                    "configuration_id": configuration.pk, "generation": configuration.generation,
                    "channel": "whatsapp", "operation": "request",
                    "error_code": code, "retryable": True})
                return failure(code, retryable=True, ambiguous=dispatch.dispatched, dispatched=dispatch.dispatched), None
        retry = response.headers.get("Retry-After", "")
        delay = min(int(retry), 3600) if isinstance(retry, str) and re.fullmatch(r"[0-9]{1,6}", retry) else None
        result = error_result(response.status_code, data, delay)
        error = data.get("error") if isinstance(data, dict) else None
        if message_post and 500 <= response.status_code < 600 and not (
                isinstance(error, dict) and type(error.get("code")) is int):
            result = replace(result, ambiguous=True)
    logger.warning("notification.meta_request_failed", extra={
        "configuration_id": configuration.pk, "generation": configuration.generation,
        "error_code": result.error_code, "retryable": result.retryable})
    return replace(result, dispatched=dispatch.dispatched), None


def send_message(configuration, destination, content, *, cutoff=None):
    if not isinstance(destination, str) or not PHONE.fullmatch(destination):
        return failure("invalid_endpoint")
    values = credentials(configuration)
    if not values:
        return failure("not_configured")
    result, data = graph(configuration, "POST", f"{values['phone_number_id']}/messages", payload={
        "messaging_product": "whatsapp", "recipient_type": "individual",
        "to": destination[1:], **content}, cutoff=cutoff)
    if not result.accepted:
        if result.error_code == "blocked":
            from .messaging.stops import suppress_recipient
            from .messaging.protections import recipient_hash
            from .notification_sender import configuration_sender_key
            suppress_recipient("whatsapp", configuration_sender_key(configuration),
                recipient_hash("phone", destination), reason="provider_opt_out")
        return result
    messages = data.get("messages")
    provider_id = messages[0].get("id") if isinstance(messages, list) and messages and isinstance(messages[0], dict) else None
    if not isinstance(provider_id, str) or not 0 < len(provider_id) <= 255:
        # A 2xx without a correlatable id is ambiguous, never a delivery success.
        return failure("provider_error", retryable=True, ambiguous=result.dispatched, dispatched=result.dispatched)
    return replace(result, provider_id=provider_id)
