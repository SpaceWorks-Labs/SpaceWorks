"""The adapter push secret (derived, never stored) and its signature."""
import hashlib
import hmac

from django.conf import settings


def secret_for(webhook):
    key = hashlib.sha256(settings.SECRET_KEY.encode("utf-8") + b"adapter-webhook").digest()
    message = f"{webhook.makerspace_id}:{webhook.pk}:{webhook.secret_version}".encode("utf-8")
    return "whsec_" + hmac.new(key, message, hashlib.sha256).hexdigest()


def sign(secret, timestamp, body):
    return hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
