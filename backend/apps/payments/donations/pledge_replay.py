"""A repeated pledge request: find the pledge it already made, and answer the same way again."""
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.translation import gettext
from rest_framework.response import Response

from apps.constants import PRIVATE_NO_STORE_HEADERS

from . import serializers_public as s
from .gates import DonationRefused
from .identity import PLEDGE_SALT, _person, link_token
from .models import DonationPledge


def _prior_pledge(space, key, fingerprint):
    pledge = DonationPledge.objects.filter(makerspace=space, idempotency_key=key).first()
    if pledge is not None and not constant_time_compare(pledge.request_fingerprint, fingerprint):
        raise DonationRefused(gettext("This Idempotency-Key belongs to another pledge."), "idempotency_key_reused")
    return pledge


def _pledge_response(pledge, *, replay):
    from .serializers_staff import pledge_status

    token = link_token(pledge, "manage_secret", PLEDGE_SALT) if pledge.donor_id is None else ""
    return Response(s.PledgeStatusSerializer(pledge_status(pledge, token=token)).data,
                    status=200 if replay else 201, headers=PRIVATE_NO_STORE_HEADERS)


def _pledge_fingerprint(request, data, *, salt="donation-pledge-intent"):
    # A replay by a guest must prove knowledge of the original code as well as the key.
    # A keyed digest keeps that code and the tax details out of stored replay metadata.
    person = _person(request.user)
    values = dict(data)
    if person:
        for field in ("donor_name", "donor_email", "email_code"):
            values.pop(field, None)
    return keyed_intent(getattr(person, "pk", None), values, salt=salt)


def keyed_intent(actor_id, values, *, salt):
    intent = json.dumps([actor_id, values], cls=DjangoJSONEncoder, sort_keys=True)
    return salted_hmac(salt, intent, algorithm="sha256").hexdigest()
