"""D01 raw / signed / hand-parsed request bodies that declare NO serializer fields (round 5, decision 581/670).

A route whose request body is signed provider bytes, a form or JSON read by hand, or no body at all has no DRF field
to bound, so the field-boundary census cannot invent one. The input contract is instead PROVEN per route, and
re-proven on every run, from four static facts (a later edit that breaks any of them turns the record red again):

1. the route is registered here by (view class, method) with the exact set of request attributes its mounted
   handler may read (``reads``) - D09's ``request_reads`` must stay inside it, so a new ``request.query_params`` or
   ``request.FILES`` read is not silently covered;
2. D01's own classifier still maps the operation to "no schema, no serializer variant" and
   ``handler_serializers`` (every ``Serializer(data=...)`` constructed from the handler's call graph) is empty -
   a serializer added later makes the route an ordinary field route again;
3. anonymous provider callbacks still declare ``authentication_classes = []`` (the signature is the authority);
4. every ``markers`` text is still in the source of the view class and its app bases (a fingerprint of the exact
   hand-parsing the reason describes).

The signed payment webhooks keep D09's executable behaviour proof (``d09_raw_body.raw_body_outcomes``: correctly
signed body -> 200, other secret -> 400) and the tenant-import archive chunk keeps D09's executable parser proof
(``d09_bodies.binary_chunk_outcomes``); this module only joins them to D01's obligation.
"""
import inspect
from dataclasses import dataclass


@dataclass(frozen=True)
class Raw:
    reads: frozenset
    reason: str
    anonymous: bool = True
    markers: tuple = ()


def raw(reads, reason, **kwargs):
    return Raw(frozenset(reads), reason, **kwargs)


SIGNED = "Signed provider callback: the body is authenticated as raw bytes by its signature and parsed by hand"
RAW_INPUTS = {
    ("StripeWebhookView", "POST"): raw({"body"}, SIGNED + "; behaviour: d09_raw_body.raw_body_outcomes."),
    ("RazorpayWebhookView", "POST"): raw({"body"}, SIGNED + "; behaviour: d09_raw_body.raw_body_outcomes."),
    ("StripeConnectWebhookView", "POST"): raw({"body"}, SIGNED + "; behaviour: d09_raw_body.raw_body_outcomes."),
    ("StripeHostingCallbackView", "POST"): raw(
        (), SIGNED + " (the handler delegates to _ProviderCallbackView.receive).", markers=("request.body",)),
    ("RazorpayHostingCallbackView", "POST"): raw(
        (), SIGNED + " (the handler delegates to _ProviderCallbackView.receive).", markers=("request.body",)),
    ("MetaMessagingWebhookView", "POST"): raw(
        {"body"}, SIGNED + ": X-Hub-Signature-256 covers the raw JSON, then json.loads + meta_payloads.",
        markers=("verify_meta(raw, secret, signature)",)),
    ("TwilioMessagingWebhookView", "POST"): raw(
        {"data"}, SIGNED + ": the X-Twilio-Signature form callback, read through twilio_payload.",
        markers=("credential, data = None, readable_data(request)", "twilio_payload(data, kind)")),
    ("ChatInboundView", "POST"): raw(
        {"body", "data"}, "Acknowledge-only chat callback: Slack HMAC, Mattermost token or Discord Ed25519 "
        "authenticates it before the payload is parsed, and the body is capped at 1 MiB.",
        markers=("len(request.body) > 1024 * 1024",)),
    ("ApplePassLogView", "POST"): raw(
        (), "Apple device diagnostics: the handler reads nothing from the request and stores or logs nothing.",
        markers=("nothing is stored or logged",)),
    # 1290 sweep: pin the typed, bounded push token check before registration; backend/apps/card_designs/wallet/views_apple.py:55-63
    ("ApplePassRegistrationView", "POST"): raw(
        {"data"}, "Apple PassKit registration: the ApplePass authorization header is checked first. "
        "A JSON object must supply a nonblank string token of at most PUSH_TOKEN_MAX characters.",
        markers=('request.data.get("pushToken") if isinstance(request.data, dict) else None',
                 'if not isinstance(push, str) or len(push) > PUSH_TOKEN_MAX or not PUSH_TOKEN_SHAPE.fullmatch(push):',
                 'raise ValidationError({"detail": gettext("Send a valid push token.")})')),
    **{(view, "POST"): raw(
        {"data"}, "Signed device call without input: the device signature covers the raw body, which may be empty or an "
        "object; its text must be storable and its keys are not read (test_http_signed_census_D01 runs it).",
        anonymous=False, markers=("check_optional_body(request)",))
       for view in ("AdapterCommandLeaseView", "AdapterJobLeaseView", "AdapterArtifactCompleteView")},
    ("OneClickUnsubscribeView", "POST"): raw(
        {"data"}, "RFC 8058 one-click unsubscribe: the signed path token is the authority and the only body key is "
        "the literal List-Unsubscribe=One-Click, compared by hand (anything else is a 400).",
        markers=('request.data.get("List-Unsubscribe") != "One-Click"',)),
    ("PasskeyDetailView", "DELETE"): raw(
        (), "Remove a passkey: the passkey id in the path and the authenticated session are the whole input; the "
        "operation is annotated request=None.", anonymous=False),
}


def class_source(cls):
    return "".join(inspect.getsource(owner) for owner in cls.__mro__ if owner.__module__.startswith("apps."))


def raw_input_reason(operation, contract):
    """The reviewed reason when this operation is a proven raw/bodyless route, else None (also proves it)."""
    cls = getattr(operation.callback, "cls", None)
    if cls is None:
        return None
    from tests.census.adapters import d09_bodies
    if d09_bodies.is_binary_chunk(operation):
        handler = getattr(cls, operation.method.lower())
        assert d09_bodies.binary_chunk_contract(operation, handler).kind == "binary_body"
        d09_bodies.binary_chunk_outcomes(operation)
        return "octet-stream chunk decoded by OffsetChunkParser (d09_bodies.binary_chunk_outcomes executes it)"
    entry = RAW_INPUTS.get((cls.__name__, operation.method))
    if entry is None:
        return None
    from tests.census.adapters.d01_source import handler_serializers
    from tests.census.adapters.d09_inputs import request_reads
    assert contract.variants == () and contract.errors == (("request_schema", "no_schema"),), (
        operation.key, "a request schema/serializer now exists: no longer a raw route", contract)
    assert handler_serializers(operation) == (), (operation.key, "the handler builds an input serializer")
    reads = request_reads(getattr(cls, operation.method.lower()))
    assert reads <= entry.reads, (operation.key, "reads request attributes the raw contract does not cover", reads)
    if entry.anonymous:
        assert list(cls.authentication_classes) == [], (operation.key, "an anonymous callback gained a session")
    source = class_source(cls)
    for marker in entry.markers:
        assert marker in source, (operation.key, "hand-parsing fingerprint changed", marker)
    return entry.reason
