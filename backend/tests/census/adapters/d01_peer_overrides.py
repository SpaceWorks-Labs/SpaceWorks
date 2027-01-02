"""D01 round 10: sibling values a boundary case must change so the case itself does not break a peer rule.

A boundary overlays ONE field onto the complete valid body. Some serializers tie that field to a sibling
(``exactly one of product_id / asset_id``, ``https call to action needs url``); the overlay then trips the
peer rule instead of the bound under test. Each entry names the PARENT serializer class, the field, and the
sibling edit that keeps the peer rule satisfied for that case value. Nothing here relaxes the field's own
bounds, and the peer rule stays enforced by the product validator (the entry only chooses a consistent sibling).
"""
from rest_framework import serializers as s

DROP, SET = "drop", "set"


def _other_platform(value):
    # Web delivery needs the web platform; every other platform is a device login (needs an attestation challenge).
    return {SET: {"delivery": "web"}} if value == "web" else {SET: {"delivery": "device", "challenge": "x"}}


def _cta(value):
    # The sampled call to action carries BOTH optional siblings; validate_ctas wants exactly the keys of its kind.
    if value == "https":
        return {DROP: ("target",), SET: {"url": "https://example.com/census"}}
    return {DROP: ("url",), SET: {"target": "event"}}


PEERS = {
    ("DecisionSubjectInput", "cohort_id"): lambda value: {DROP: ("application_id",)},
    ("StockTransferLineInputSerializer", "asset_id"): lambda value: {DROP: ("product_id",)},
    ("BroadcastCtaSerializer", "kind"): _cta,
    ("BroadcastCtaSerializer", "label"): lambda value: _cta("navigation"),
    ("BroadcastCtaSerializer", "url"): lambda value: {DROP: ("target",), SET: {"kind": "https"}},
    ("BroadcastCtaSerializer", "target"): lambda value: {DROP: ("url",), SET: {"kind": "navigation"}},
    ("SocialNonceSerializer", "client_platform"): _other_platform,
    ("ResolveRenewalCreditReviewSerializer", "credit_ids"): lambda value: {SET: {"currency": "usd"}},
    ("ResolveRenewalCreditReviewSerializer", "currency"): lambda value: {SET: {"credit_ids": [1]}},
    ("IssueRejectSerializer", "disposition"): lambda value: (
        {SET: {"asset_qr_payload": "census-asset", "broken": 1}} if value == "damaged"
        else {DROP: ("asset_qr_payload",), SET: {"item_id": 1}}
    ),
}


def parent_of(root, path):
    node = root
    for part in path[:-1]:
        if isinstance(part, int):
            node = node.child if hasattr(node, "child") else node.child_relation
        elif isinstance(node, s.DictField):
            node = node.child
        else:
            node = node.fields[part]
    return node


def apply_peers(root, path, body, value):
    """``body`` with the registered sibling edits of ``path`` applied (a copy is never needed: caller owns it)."""
    if not path or isinstance(path[-1], int):
        return body
    entry = PEERS.get((type(parent_of(root, path)).__name__, path[-1]))
    if entry is None:
        return body
    holder = body
    for part in path[:-1]:
        holder = holder[part]
    edits = entry(value)
    for key in edits.get(DROP, ()):
        holder.pop(key, None)
    holder.update(edits.get(SET, {}))
    return body


def _one_subject(holder, omitted=None):
    if "application_id" in holder and "cohort_id" in holder:
        holder.pop("cohort_id")


def _one_line_target(holder, omitted=None):
    if "product_id" in holder and "asset_id" in holder:
        holder.pop("asset_id")


def _https_cta_url(holder, omitted=None):
    """One typed shape: navigation (target) unless ``target`` is the omitted optional, then https (url)."""
    if omitted == "target":
        holder.pop("target", None)
        holder["kind"], holder["url"] = "https", "https://example.com/census"
    else:
        holder.pop("url", None)
        holder["kind"], holder["target"] = "navigation", "event"


def _issue_reject(holder, omitted=None):
    if omitted == "item_id":
        holder.update(asset_qr_payload="census-asset", broken=1, disposition="needs_fix")


def _renewal_credit_review(holder, omitted=None):
    if omitted == "currency":
        holder["credit_ids"] = []


# Complete sampled bodies satisfy every field at once; these serializers tie sibling fields together, so the
# sample itself must pick one consistent shape before an OPTIONAL sibling is omitted.
SETTLE = {"DecisionSubjectInput": _one_subject, "StockTransferLineInputSerializer": _one_line_target,
          "BroadcastCtaSerializer": _https_cta_url, "IssueRejectSerializer": _issue_reject,
          "ResolveRenewalCreditReviewSerializer": _renewal_credit_review}


def settle_peers(root, path, body):
    """``body`` with each registered serializer on the way to ``path`` made internally consistent."""
    node, holder = root, body
    for part in path[:-1]:
        if isinstance(part, int):
            node = node.child if hasattr(node, "child") else node.child_relation
        elif isinstance(node, s.DictField):
            node = node.child
        else:
            node = node.fields[part]
        holder = holder[part] if isinstance(holder, (dict, list)) and (
            part in holder if isinstance(holder, dict) else part < len(holder)) else None
        if holder is None:
            return body
        settle = SETTLE.get(type(node).__name__)
        if settle is not None and isinstance(holder, dict):
            settle(holder, path[-1])
    return body


def context_for(variant, path, value, context):
    """Request context a boundary case needs (a device session) so the case is judged on the bound, not the transport.

    ``SocialLinkSerializer.validate_client_platform`` accepts web only from a browser session and android/ios only from
    a device session (``request.device_grant``); the browser transport therefore refused the two device choices.
    """
    name = (variant if isinstance(variant, type) else type(variant)).__name__
    if name == "SocialLinkSerializer" and path == ("client_platform",) and value != "web":
        from types import SimpleNamespace
        return {**context, "request": SimpleNamespace(device_grant=object())}
    return context


BLANK_WHEN_PEER = {"endpoint", "dsn", "vapid_public_key"}


def blank_unapproved(root, path, body):
    """Telemetry/Firebase envelopes: the shared sampler's text for an origin/DSN/VAPID key is not an operator-approved
    value, so every such sibling the case does not itself target is sent blank (each allows blank), keeping the bound
    under test the only thing the decode can refuse."""
    if type(root).__name__ not in {"TelemetryEnvelopeSerializer", "FirebaseWebWriteSerializer"}:
        return body

    def walk(node, trail):
        if isinstance(node, dict):
            for key, value in list(node.items()):
                if key in BLANK_WHEN_PEER and isinstance(value, str) and (*trail, key) != tuple(path):
                    node[key] = ""
                else:
                    walk(value, (*trail, key))
    walk(body, ())
    return body
