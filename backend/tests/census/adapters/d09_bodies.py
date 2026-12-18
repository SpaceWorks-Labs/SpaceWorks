"""D09 adapters for inputs without a concrete OpenAPI request serializer.

* Documented JSON-schema bodies (the signed Device Adapter API): the OpenAPI request IS the raw JSON-Schema
  dict the handler validates with `apps.devices.adapters.schema.errors`. D01 already proves each such
  document is finite and that the validator accepts every boundary and refuses one past it
  (`tests/census/adapters/d01_json_schema.py`). The D09 adapter runs those SAME executable checks for the
  operation, so the decoder oracle is the documented schema, never an invented serializer.
* The tenant-import archive chunk (`TenantImportArchiveChunkView.patch`): the body is an octet stream decoded
  by `OffsetChunkParser` (length from `Content-Length`, 1..8 MiB, refused when short) plus an `Upload-Offset`
  header checked by a digit regex. The adapter executes the real parser on valid, boundary and hostile
  lengths and ties the view to that parser and regex by source.
* Provider callbacks and Apple registration exercise the mounted protocol. Inbox read-all exercises its
  query serializer directly because the handler reads no request body.
"""
import inspect
import io
import re
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ParseError

from tests.census.adapters.d09_inputs import InputContract, request_reads

CHUNK_VIEW, CHUNK_METHOD = "TenantImportArchiveChunkView", "PATCH"
OFFSET_REGEX = "[0-9]{1,20}"
CHAT_ACK = {
    "notification-slack-inbound": {"challenge": "d07"},
    "notification-discord-inbound": {"type": 1},
    "notification-mattermost-inbound": {"ok": True},
}


def view_name(operation):
    return getattr(getattr(operation.callback, "cls", None), "__name__", "")


def documented(operation):
    from tests.census.adapters.d01_json_schema import documented_body
    return documented_body(operation)


def json_body_contract(operation, handler):
    """InputContract when the documented request body is a raw JSON-schema dict, else None."""
    if documented(operation) is None:
        return None
    assert "data" in request_reads(handler), (operation.key, "documented JSON body but the handler reads no request.data")
    return InputContract("json_body", "The request body is the documented JSON-schema dict the handler validates; "
                         "D01's executable finite/boundary/omission checks are run for it (d09_bodies).")


def is_json_body(operation):
    return documented(operation) is not None


def json_body_outcomes(operation):
    from tests.census.adapters.d01_json_schema import assert_boundaries, assert_finite
    document = documented(operation)
    assert document is not None, operation.key
    # 1290 sweep: event data is bounded by the capability decoder after the envelope; backend/apps/devices/services_adapter_status.py:105-110
    if operation.name == "devices:device-adapter-events":
        from tests.census.adapters.d09_device_events import assert_event_value_outcomes

        assert_event_value_outcomes(operation)
    else:
        assert_finite(operation, document)
    assert_boundaries(operation, document)
    assert_boundaries(operation, document, omission=True)
    one = {"path": operation.path, "validated": True, "json_schema_body": True}
    return {"browser": one, "native": one}


def is_binary_chunk(operation):
    return view_name(operation) == CHUNK_VIEW and operation.method == CHUNK_METHOD


def explicit_input_outcomes(operation, world):
    if operation.method != "POST":
        return None
    name = operation.name.rsplit(":", 1)[-1]
    if name in CHAT_ACK:
        return chat_outcomes(operation, world, name)
    # 1290 sweep: the signed link supplies the recipient and tenant; backend/apps/notifications/views_preferences.py:98-119
    if name == "one-click-unsubscribe":
        from tests.census.adapters.d09_unsubscribe import unsubscribe_outcomes

        return unsubscribe_outcomes(operation)
    if name == "inbox-read-all" and view_name(operation) == "InboxReadAllView":
        return inbox_query_outcomes(operation, world)
    if view_name(operation) in {"TwilioMessagingWebhookView", "MetaMessagingWebhookView"}:
        from tests.census.adapters.d09_raw_body import messaging_outcomes

        return messaging_outcomes(operation, world)
    if name == "wallet-apple-registration" and view_name(operation) == "ApplePassRegistrationView":
        return apple_registration_outcomes(operation)
    return None


def chat_outcomes(operation, world, name):
    # 1290 sweep: execute the mounted signed protocol and exact acknowledgement;
    # backend/apps/integrations/notification_slack_views.py:117,129,145,157
    from django.core.cache import cache
    from django.db import transaction
    from django.test import override_settings
    from django.urls import resolve, reverse
    from rest_framework.test import APIClient
    from tests.census.assertions_census_D07 import rollback_block
    from tests.census.inv_lane_c_08_D07 import WEBHOOKS, environment

    settings = SimpleNamespace()
    environment(SimpleNamespace(bare_name=name), settings)
    hook = WEBHOOKS[name, "POST"]
    with override_settings(**vars(settings)), rollback_block():
        context = hook.seed(world.space)
        path = reverse(operation.name, kwargs=hook.url(context, world.space.pk))
        assert resolve(path).func is operation.callback
        request = hook.signed(context)
        client = APIClient()
        cache.clear()
        valid = client.post(path, request["data"], content_type="application/json", **request["headers"])
        assert (valid.status_code, valid.json()) == (200, CHAT_ACK[name])
        cache.clear()
        # Each valid payload is an object. These bodies carry no authenticating
        # token or signature, and the response must not disclose configuration.
        refused = client.post(path, b'{"type":1,"token":"invalid"}', content_type="application/json")
        missing = reverse(operation.name, kwargs=hook.url(context, hook.missing))
        absent = client.post(missing, b'{"type":1,"token":"invalid"}', content_type="application/json")
        for response in (refused, absent):
            assert response.status_code == 403
            assert response.json() == {"code": "invalid_signature", "detail": "The request signature is not valid."}
        transaction.set_rollback(True)
    outcome = {"path": path, "validated": True, "valid": 200, "invalid": 403, "code": "invalid_signature"}
    return {"browser": outcome, "native": outcome}


def inbox_query_outcomes(operation, world):
    # 1290 sweep: the optional family comes from the query string;
    # backend/apps/notifications/views_inbox.py:30,116
    from rest_framework.exceptions import ValidationError
    from tests.census.adapters.d09_factory import mounted_path
    from apps.notifications.views_inbox import InboxFamilyFilter

    handler = operation.callback.cls.post
    assert request_reads(handler) == {"query_params"}
    assert "InboxFamilyFilter(data=request.query_params)" in inspect.getsource(handler)
    assert InboxFamilyFilter().run_validation({}) == {}
    assert InboxFamilyFilter().run_validation({"feature": "shop"}) == {"feature": "shop"}
    with pytest.raises(ValidationError) as failure:
        InboxFamilyFilter().run_validation({"feature": "__census_unknown_family__"})
    assert failure.value.status_code == 400
    assert failure.value.get_codes() == {"feature": ["invalid_choice"]}
    path = mounted_path(operation, world)
    outcome = {"path": path, "validated": True, "query": {"feature": "shop"},
               "invalid": 400, "code": "invalid_choice"}
    return {"browser": outcome, "native": outcome}


def apple_registration_outcomes(operation):
    # 1290 sweep: bind the pass token and assert the pushToken decoder and device write;
    # backend/apps/card_designs/wallet/views_apple.py:33,55, backend/apps/card_designs/wallet/devices.py:14
    from cryptography.fernet import Fernet
    from django.db import transaction
    from django.test import override_settings
    from django.urls import resolve, reverse
    from rest_framework.test import APIClient
    from apps.card_designs.models import MakerspaceWalletCredentials, WalletDeviceRegistration, WalletPass
    from apps.card_designs.wallet.credentials import auth_token, digest
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.assertions_census_D07 import rollback_block
    from tests.l3_local.helpers import card_space, issue, member

    device = "census-d09-device"
    serial = "census-d09-pass"
    pass_type = "pass.test.d09"
    with override_settings(API_CLIENT_ENC_KEY=Fernet.generate_key().decode()), rollback_block():
        space = card_space("d09-wallet", features=("membership.wallet_passes",))
        with boundary_tenant_write(space.pk):
            card = issue(space, member(space)[1])
        credentials = MakerspaceWalletCredentials(makerspace=space, apple_pass_type_id=pass_type, apple_team_id="TEAM")
        # Registration only resolves the configured pass type. It never signs pass content.
        for field in ("apple_cert_pem", "apple_key_pem", "apple_wwdr_pem"):
            credentials.set_secret(field, "census-registration-fixture")
        credentials.save()
        token = auth_token(serial)
        row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial=serial,
                                        pass_type_id=pass_type, auth_token_digest=digest(token), content_digest="x")
        path = reverse(operation.name, kwargs={"device": device, "pass_type": pass_type, "serial": serial})
        assert resolve(path).func is operation.callback
        client = APIClient()
        allowed = {"HTTP_AUTHORIZATION": f"ApplePass {token}"}
        wrong_token = client.post(path, {"pushToken": "census-token"}, format="json",
                                  HTTP_AUTHORIZATION=f"ApplePass {auth_token('other-census-pass')}")
        assert (wrong_token.status_code, wrong_token.content) == (401, b"")
        invalid = client.post(path, {"pushToken": 7}, format="json", **allowed)
        assert (invalid.status_code, invalid.json()) == (400, {"code": "invalid", "detail": "Send a valid push token."})
        registrations = WalletDeviceRegistration.objects.filter(wallet_pass=row)
        assert registrations.count() == 0
        valid = client.post(path, {"pushToken": "census-token"}, format="json", **allowed)
        assert (valid.status_code, valid.content) == (201, b"")
        assert list(registrations.values_list("device_digest", "push_token")) == [(digest(device), "census-token")]
        transaction.set_rollback(True)
    outcome = {"path": path, "validated": True, "valid": 201, "invalid": 400, "code": "invalid", "field": "pushToken"}
    return {"browser": outcome, "native": outcome}


def binary_chunk_contract(operation, handler):
    if not is_binary_chunk(operation):
        return None
    assert "data" in request_reads(handler), (operation.key, "the chunk handler no longer reads request.data")
    return InputContract("binary_body", "The body is an octet stream decoded by OffsetChunkParser; its Content-Length "
                         "bounds and the Upload-Offset header are executed by the D09 chunk adapter.")


def parse(length, payload):
    from apps.tenant_migration.import_chunk_parser import OffsetChunkParser
    request = SimpleNamespace(META={"CONTENT_LENGTH": length})
    return OffsetChunkParser().parse(io.BytesIO(payload), parser_context={"request": request})


def binary_chunk_outcomes(operation):
    from apps.tenant_migration.import_chunk_parser import CHUNK_MAX_BYTES, OffsetChunkParser
    cls = operation.callback.cls
    assert list(cls.parser_classes) == [OffsetChunkParser], (operation.key, "the chunk view lost its bounded parser")
    source = inspect.getsource(cls.patch)
    assert 'request.headers.get("Upload-Offset"' in source and f'r"{OFFSET_REGEX}"' in source, (
        operation.key, "the Upload-Offset header is no longer digit-checked")
    assert re.fullmatch(OFFSET_REGEX, "0") and not any(re.fullmatch(OFFSET_REGEX, bad) for bad in (
        "", "-1", "1.5", " 1", "1 ", "abc", "9" * 21))
    assert parse("1", b"a") == b"a" and parse("3", b"abc") == b"abc"
    assert parse(str(CHUNK_MAX_BYTES), b"x" * CHUNK_MAX_BYTES) == b"x" * CHUNK_MAX_BYTES
    for refused in ("", "abc", "-1", "0", "1.5", " 1", "1" * 21, str(CHUNK_MAX_BYTES + 1)):
        try:
            parse(refused, b"abc")
        except ParseError:
            continue
        raise AssertionError((operation.key, "Content-Length accepted", refused))
    for short in (b"", b"ab"):
        try:
            parse("3", short)
        except ParseError:
            continue
        raise AssertionError((operation.key, "a body shorter than Content-Length was accepted", short))
    one = {"path": operation.path, "validated": True, "binary_chunk": True}
    return {"browser": one, "native": one}
