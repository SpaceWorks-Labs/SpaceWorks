"""Lane C inventory shard, part 10 (CEN-CD): the remaining signed provider callbacks.

Importing never touches the database. `hooks(Hook, config, secret)` returns the extra `WEBHOOKS` entries of `inv_lane_c_08_D07`
(the Hook class and its helpers are passed in so the two modules do not import each other): Meta messaging, Twilio messaging (SMS), Twilio
WhatsApp, and the Stripe and Razorpay callbacks (addressed by a space's `public_code`, signed with the space's own webhook secret).
Every secret is a throw-away test value derived from the space id, written by the surface production uses: `reserve_sender` for the
messaging senders, the settings model's own sealing setters for the payment secrets, `ChannelConfiguration.set_credentials` for WhatsApp.
"""
import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlencode


def _tag(space):
    return hashlib.md5(f"d07-c10-{space.pk}".encode()).hexdigest()


def _admitted(space):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(space.pk)


# ---- messaging (Meta + Twilio SMS), the sender claim `reserve_sender` writes --------------------------------------------------------
def seed_meta_messaging(space):
    from apps.integrations.messaging.senders import reserve_sender
    tag = _tag(space)
    with _admitted(space):
        reserve_sender(sender_key=f"meta:{tag[:10]}:{tag[10:20]}", channel="whatsapp", owner="makerspace", makerspace=space,
                       webhook_secret="meta-" + tag, verify_token="verify-" + tag)
    return {"space": space, "tag": tag}


def meta_messaging_url(ctx, value):
    return {"makerspace_id": value}


def sign_meta_messaging_post(ctx):
    tag = ctx["tag"]
    document = {"entry": [{"id": tag[:10], "changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": tag[10:20]}, "statuses": [], "messages": [], "contacts": []}}]}]}
    raw = json.dumps(document, separators=(",", ":")).encode()
    return {"data": raw, "headers": {"HTTP_X_HUB_SIGNATURE_256": "sha256=" + hmac.new(("meta-" + tag).encode(), raw, hashlib.sha256).hexdigest()}}


def sign_meta_messaging_get(ctx):
    return {"query": {"hub.mode": "subscribe", "hub.verify_token": "verify-" + ctx["tag"], "hub.challenge": "d07challenge"}}


def seed_twilio_sms(space):
    from apps.integrations.messaging.senders import reserve_sender
    tag = _tag(space)
    sid, number, token = "AC" + tag, f"+1415555{space.pk % 10000:04d}", "t" * 24 + tag[:8]
    with _admitted(space):
        reserve_sender(sender_key=f"twilio:{sid}:{number}", channel="sms", owner="makerspace", makerspace=space, webhook_secret=token)
    return {"space": space, "sid": sid, "number": number, "token": token}


def twilio_sms_url(ctx, value):
    return {"makerspace_id": value}


def _twilio_sms(kind):
    def sign(ctx):
        from django.http import QueryDict
        from django.urls import reverse
        from apps.integrations.messaging.webhook_signatures import twilio_signature
        if kind == "inbound":
            fields = {"AccountSid": ctx["sid"], "To": ctx["number"], "From": "+14155559999", "MessageSid": "SM" + "1" * 32, "Body": "Hello"}
        else:
            fields = {"AccountSid": ctx["sid"], "From": ctx["number"], "To": "+14155559999", "MessageSid": "SM" + "1" * 32,
                      "MessageStatus": "delivered", "NumSegments": "1"}
        body = urlencode(fields)
        path = reverse("messaging-twilio-" + kind, kwargs={"makerspace_id": ctx["space"].pk})
        signature = twilio_signature(ctx["token"], "https://callbacks.example.test" + path, QueryDict(body))
        return {"data": body.encode(), "headers": {"HTTP_X_TWILIO_SIGNATURE": signature}, "content_type": "application/x-www-form-urlencoded"}
    return sign


# ---- Twilio WhatsApp: the channel configuration with its own public base URL and auth token --------------------------------------
def seed_twilio_whatsapp(config):
    def seed(space):
        tag = _tag(space)
        creds = {"account_sid": "AC" + tag, "auth_token": hashlib.md5(("token" + tag).encode()).hexdigest(),  # validate_credentials: 32 hex
                 "whatsapp_sender": f"+1415556{space.pk % 10000:04d}",
                 "public_base_url": "https://api.example.test"}
        row = config(space, "whatsapp", "twilio", creds, "wa-business-" + tag[:8])
        return {"space": space, "config": row, "creds": creds}
    return seed


def twilio_whatsapp_url(kind):
    """Only the status route carries a delivery id (the inbound route would not reverse with one)."""
    def url(ctx, value):
        return {"makerspace_id": value, "generation": ctx["config"].generation, **({"delivery_id": 1} if kind == "status" else {})}
    return url


def _twilio_whatsapp(kind):
    def sign(ctx):
        from django.urls import reverse
        creds, space = ctx["creds"], ctx["space"]
        if kind == "inbound":
            fields = {"AccountSid": creds["account_sid"], "MessageSid": "SM" + "2" * 32, "From": "whatsapp:+14155550123",
                      "To": "whatsapp:" + creds["whatsapp_sender"], "Body": "Hello"}
            path = reverse("whatsapp-twilio-inbound", kwargs={"makerspace_id": space.pk, "generation": ctx["config"].generation})
        else:
            fields = {"AccountSid": creds["account_sid"], "MessageSid": "SM" + "2" * 32, "From": "whatsapp:" + creds["whatsapp_sender"],
                      "To": "whatsapp:+14155550123", "MessageStatus": "delivered"}
            path = reverse("whatsapp-twilio-status", kwargs={"makerspace_id": space.pk, "generation": ctx["config"].generation, "delivery_id": 1})
        material = creds["public_base_url"] + path + "".join(key + fields[key] for key in sorted(fields))
        signature = base64.b64encode(hmac.new(creds["auth_token"].encode(), material.encode(), hashlib.sha1).digest()).decode()
        return {"data": urlencode(fields).encode(), "headers": {"HTTP_X_TWILIO_SIGNATURE": signature},
                "content_type": "application/x-www-form-urlencoded"}
    return sign


# ---- Stripe and Razorpay: addressed by the space's public code, signed with the space's own webhook secret ------------------------
def seed_payments(space):
    from apps.payments.models import MakerspacePaymentSettings
    tag = _tag(space)
    with _admitted(space):
        row = MakerspacePaymentSettings.for_makerspace(space)
        row.set_stripe_secret_key("sk_test_" + tag)
        row.set_stripe_webhook_secret("whsec_" + tag)
        row.razorpay_key_id = "rzp_test_" + tag[:14]
        row.set_razorpay_key_secret("rzp-secret-" + tag)
        row.set_razorpay_webhook_secret("rzp-hook-" + tag)
        row.save()
    return {"space": space, "tag": tag}


def payments_url(ctx, value):
    return {"public_code": value}


def sign_stripe(ctx):
    raw = json.dumps({"id": "evt_d07_" + ctx["tag"][:12], "object": "event", "type": "d07.ignored", "data": {"object": {}}},
                     separators=(",", ":")).encode()
    stamp = str(int(time.time()))
    digest = hmac.new(("whsec_" + ctx["tag"]).encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return {"data": raw, "headers": {"HTTP_STRIPE_SIGNATURE": f"t={stamp},v1={digest}"}}


def sign_razorpay(ctx):
    raw = json.dumps({"event": "d07.ignored", "payload": {}}, separators=(",", ":")).encode()
    digest = hmac.new(("rzp-hook-" + ctx["tag"]).encode(), raw, hashlib.sha256).hexdigest()
    return {"data": raw, "headers": {"HTTP_X_RAZORPAY_SIGNATURE": digest, "HTTP_X_RAZORPAY_EVENT_ID": "evt-d07-" + ctx["tag"][:12]}}


def hooks(Hook, config, secret):
    meta_pair = ((403, None), (403, None), "apps/integrations/views_messaging_webhooks.py:93-114: a bad signature, an unknown space and a foreign space share ONE refusal")
    twilio_pair = ((403, None), (403, None), "apps/integrations/views_messaging_webhooks.py:77-79 (Twilio SMS) one 403 for an unmatched sender, secret or space")
    wa_pair = ((403, "permission_denied"), (403, "permission_denied"), "apps/integrations/notification_wa_twilio_views.py:108-112: no verified candidate for the space")
    payments_pair = ((400, None), (400, None), "apps/payments/views.py: an unknown code, an unconfigured space and a bad signature share ONE 400 (decision 1129(d))")
    by_code = {"selector": "public_code", "ref": lambda space: space.public_code}
    return {
        ("messaging-meta", "POST"): Hook(seed_meta_messaging, meta_messaging_url, sign_meta_messaging_post, 200, meta_pair),
        ("messaging-meta", "GET"): Hook(seed_meta_messaging, meta_messaging_url, sign_meta_messaging_get, 200, meta_pair),
        ("messaging-twilio-inbound", "POST"): Hook(seed_twilio_sms, twilio_sms_url, _twilio_sms("inbound"), 200, twilio_pair),
        ("messaging-twilio-status", "POST"): Hook(seed_twilio_sms, twilio_sms_url, _twilio_sms("status"), 200, twilio_pair),
        ("whatsapp-twilio-inbound", "POST"): Hook(seed_twilio_whatsapp(config), twilio_whatsapp_url("inbound"), _twilio_whatsapp("inbound"), 200, wa_pair),
        ("whatsapp-twilio-status", "POST"): Hook(seed_twilio_whatsapp(config), twilio_whatsapp_url("status"), _twilio_whatsapp("status"), 200, wa_pair),
        ("stripe-webhook", "POST"): Hook(seed_payments, payments_url, sign_stripe, 200, payments_pair, **by_code),
        ("razorpay-webhook", "POST"): Hook(seed_payments, payments_url, sign_razorpay, 200, payments_pair, **by_code),
    }
