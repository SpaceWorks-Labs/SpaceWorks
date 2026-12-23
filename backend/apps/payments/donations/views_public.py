"""The public donation page, giving, pledging and the sponsor wall (#128 C-14).

Anyone may give: a signed-in person as themselves, a guest with name, email and the emailed
code. Each switch off answers 404 `feature_disabled`. Nothing here returns another person's
details, a hidden count or a PAN.
"""

import json
from decimal import Decimal

from django.core.serializers.json import DjangoJSONEncoder
from django.utils.crypto import constant_time_compare, salted_hmac

from django.db.models import Q, Sum
from django.utils import timezone

from apps.makerspaces.local_time import to_local
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from django.contrib.auth.models import AnonymousUser

from apps.apiclients.throttling import ClientTierRateThrottle
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.hardware_requests.throttles import DonationCodeClientThrottle
from apps.makerspaces.platform import feature_enabled
from apps.tenant_migration.gate_runtime import tenant_write

from . import serializers_public as s
from .gates import DONATIONS, PLEDGES, SPONSORS, DonationRefused, donation_write, public_space, require_feature, tax_key
from .identity import PLEDGE_SALT, STATUS_SALT, _person, donor_for, link_token, send_code
from .models import DonationCampaign, DonationPledge, DonationSettings
from apps.constants import PRIVATE_NO_STORE_HEADERS

ERRORS = {400: OpenApiResponse(ErrorSerializer), 404: OpenApiResponse(ErrorSerializer),
          429: OpenApiResponse(ErrorSerializer)}


class _Read:
    """Public reads share the platform's public-read budget (ClientTierRateThrottle)."""

    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_read"


class _Give:
    """Giving shares the account-less submission budget (`public_request_submit`)."""

    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = "public_request_submit"


def _locked_donor(request, space, data, key):
    """Fence identity writes, committing enabled-path failed guesses before raising."""
    verification_error = None
    with donation_write(space.pk, key, money=True, tax_request=data, no_key=False) as space:
        try:
            donor = donor_for(request, space, data)
        except ValidationError as exc:
            # consume_code has recorded the failed attempt/audit in this transaction.
            verification_error = exc
    if verification_error is not None:
        raise verification_error
    return donor


def open_campaigns(space):
    now = timezone.now()
    return DonationCampaign.objects.filter(
        Q(starts_at__isnull=True) | Q(starts_at__lte=now), Q(ends_at__isnull=True) | Q(ends_at__gt=now),
        makerspace=space, is_active=True, is_public=True)


def raised(campaign):
    from .models import Donation

    # Only gifts in the campaign's own currency count against its goal (PAY-REVIEW 0.12.0): a gift
    # takes the space's CURRENT default currency, so a mid-campaign change would otherwise add
    # rupees to dollars in a figure shown beside the goal. `reports.py` already splits by currency.
    total = Donation.objects.filter(campaign=campaign, status=Donation.Status.PAID,
                                    currency=campaign.currency).aggregate(t=Sum("amount"))["t"]
    return total or Decimal("0.00")


class DonationPageView(_Read, APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Donations"], summary="The space's donation page", auth=[],
                   description="Public. 404 `feature_disabled` while `finance.donations` is off. `nonprofit` is the "
                               "space's own legal identity (decision 242(m)); campaign `supporters` lists only "
                               "givers who chose to be named.",
                   responses={200: s.DonationPageSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        from apps.payments.availability import online_payments_enabled

        from . import nonprofit
        from .services import space_currency
        from .wall import supporters

        space = public_space(makerspace_slug)
        settings = DonationSettings.for_makerspace(space)
        today = to_local(space, timezone.now()).date()
        tax = nonprofit.receipts_available(space, settings, today)
        exemptions = nonprofit.receipt_exemptions(settings, today) if tax else []
        campaigns = [{
            "id": row.pk, "kind": row.kind, "name": row.name, "slug": row.slug, "description": row.description,
            "goal_amount": row.goal_amount, "raised_amount": raised(row), "currency": row.currency,
            "starts_at": row.starts_at, "ends_at": row.ends_at, **supporters(row)}
            for row in open_campaigns(space)[:50]]
        return Response(s.DonationPageSerializer({
            "makerspace": space.name, "intro": settings.page_intro, "currency": space_currency(space),
            "minimum_amount": settings.minimum_amount,
            "suggested_amounts": [str(value) for value in (settings.suggested_amounts or [])][:8],
            "campaigns": campaigns, "online_available": online_payments_enabled(space, "donations"),
            "recurring_available": feature_enabled(space, PLEDGES), "tax_receipts_available": bool(tax),
            "tax_registration_number": exemptions[0]["number"] if exemptions else "",
            "tax_schemes": [nonprofit.label(row["scheme"]) for row in exemptions],
            "tax_receipt_needs_pan": nonprofit.needs_pan(exemptions),
            "receipt_note": "" if tax else gettext(nonprofit.NOT_A_TAX_RECEIPT),
            "nonprofit": nonprofit.public_profile(settings), "guest_allowed": True}).data)


class DonationEmailCodeView(_Give, APIView):
    throttle_classes = [ClientTierRateThrottle, DonationCodeClientThrottle]
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(tags=["Donations"], summary="Email a one-time code to a guest giver", auth=[],
                   request=s.EmailCodeSerializer, responses={202: None, **ERRORS})
    def post(self, request, makerspace_slug):
        space = public_space(makerspace_slug)
        payload = s.EmailCodeSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        with donation_write(space.pk, no_key=False):
            send_code(space, payload.validated_data["donor_email"])
        return Response(status=202)


class DonationCreateView(_Give, APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Donations"], summary="Give to the space (one-off)",
                   description="Signed in, the gift is yours; otherwise send donor_name, donor_email and the "
                               "email_code. Returns the hosted checkout URL when online payment is on, else the "
                               "offline instructions. 400 `donor_identity_required`, `amount_below_minimum`, "
                               "`campaign_closed`, `charges_off`, `tax_receipts_unavailable`, `pan_invalid`. Audited "
                               "`donation.created`. A repeat with the same Idempotency-Key, identity and payload "
                               "answers 200 with the first gift; a changed intent is 409 `idempotency_key_reused`.",
                   parameters=[IDEMPOTENCY_HEADER], request=s.DonationCreateSerializer,
                   responses={200: s.GiftStatusSerializer, 201: s.GiftStatusSerializer,
                              409: OpenApiResponse(ErrorSerializer), **ERRORS})
    def post(self, request, makerspace_slug):
        from .services import clean_amount, create_gift, open_campaign, prior_gift
        from .tax_receipts import clean_request

        space = public_space(makerspace_slug)
        payload = s.DonationCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        raw = request.headers.get("Idempotency-Key", "").strip()
        # P2-F11: the guest's code is part of the keyed intent, so a replay proves it without consuming it again.
        key = SubmissionKey.parse(raw, actor=_person(request.user) or AnonymousUser(), operation="donation_give",
                                  payload=_pledge_fingerprint(request, data, salt="donation-gift-intent") if raw else "")
        prior = prior_gift(space, key) if key is not None else None
        if prior is not None:
            return _gift_response(*prior, status=200)
        amount = clean_amount(space, data["amount"])
        campaign = open_campaign(space, data["campaign"])
        tax = clean_request(space, data)
        donor = _locked_donor(request, space, data, DONATIONS)
        with tax_key(space, tax), tenant_write(space.pk):
            donation, payment = create_gift(space, donor, amount=amount, campaign=campaign, note=data["note"],
                                            tax=tax, recognize=data["recognize_publicly"], key=key)
        return _gift_response(donation, payment, status=201)


def _gift_response(donation, payment, *, status):
    from .services import checkout_url

    # The gift is committed first: a provider failure never loses it (the debt stays payable). A replay gets the
    # same persisted checkout URL back (`create_checkout_url` creates it exactly once).
    with tenant_write(donation.makerspace_id):
        checkout = checkout_url(payment)
    token = link_token(donation, "access_secret", STATUS_SALT) if donation.donor_id is None else ""
    return Response(s.GiftStatusSerializer(s.gift_status(donation, token=token, checkout=checkout)).data,
                    status=status, headers=PRIVATE_NO_STORE_HEADERS)


class PledgeCreateView(_Give, APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Donations"], summary="Pledge a gift every period",
                   description="Needs `finance.recurring_donations`. Each period raises one charge the giver pays; "
                               "no card is stored. 400 `charges_off` before guest proof consumption; "
                               "`tax_receipts_unavailable` before collecting new tax details. Guests get a signed "
                               "manage link. Audited `pledge.created`.",
                   parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER,
                                                description="Optional unique key, at most 64 characters. Repeat with the same identity and payload.")],
                   request=s.PledgeCreateSerializer,
                   responses={200: s.PledgeStatusSerializer, 201: s.PledgeStatusSerializer, **ERRORS})
    def post(self, request, makerspace_slug):
        from .pledges import create_pledge
        from .services import clean_amount, open_campaign
        from .tax_receipts import clean_request

        space = require_feature(public_space(makerspace_slug), PLEDGES)
        payload = s.PledgeCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) > 64:
            raise DonationRefused(gettext("The Idempotency-Key is too long."), "idempotency_key_invalid")
        fingerprint = _pledge_fingerprint(request, data) if key else ""
        # Resolve completed retries before collecting tax data or rechecking the campaign.
        if key and DonationPledge.objects.filter(makerspace=space, idempotency_key=key).exists():
            with donation_write(space.pk, PLEDGES, money=True) as locked:
                prior = _prior_pledge(locked, key, fingerprint)
                if prior is not None:
                    return _pledge_response(prior, replay=True)
        tax = clean_request(space, data)
        verification_error = None
        with tax_key(space, tax), donation_write(space.pk, PLEDGES, money=True, no_key=False) as space:
            pledge = _prior_pledge(space, key, fingerprint) if key else None
            replay = pledge is not None
            if pledge is None:
                amount = clean_amount(space, data["amount"])
                campaign = open_campaign(space, data["campaign"])
                try:
                    donor = donor_for(request, space, data)
                except ValidationError as exc:
                    # Persist the failed guest proof and its audit without creating a pledge.
                    verification_error = exc
                else:
                    pledge = create_pledge(space, donor, amount=amount, interval=data["interval"],
                                           starts_on=data["starts_on"], campaign=campaign, tax=tax,
                                           idempotency_key=key, request_fingerprint=fingerprint)
        if verification_error is not None:
            raise verification_error
        return _pledge_response(pledge, replay=replay)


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
    intent = json.dumps([getattr(person, "pk", None), values], cls=DjangoJSONEncoder, sort_keys=True)
    return salted_hmac(salt, intent, algorithm="sha256").hexdigest()


class SponsorWallView(_Read, APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Donations"], summary="The space's public sponsor wall", auth=[],
                   description="Public fields only (name, tier, logo, website, blurb). 404 while "
                               "`finance.donations` or `finance.sponsors` is off.", responses={200: s.SponsorWallSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        from .wall import wall

        space = public_space(makerspace_slug, SPONSORS)
        return Response({"results": wall(space)})


class EventSponsorWallView(_Read, APIView):
    permission_classes = [AllowAny]

    @extend_schema(tags=["Donations"], summary="Sponsors linked to one public event", auth=[],
                   description="The space sponsors linked to this event's own sponsors, public fields only. 404 for "
                               "an event that is not public and live, or while `finance.sponsors` is off.",
                   responses={200: s.SponsorWallSerializer, **ERRORS})
    def get(self, request, makerspace_slug, public_token):
        from apps.events.website_visibility import resolve

        from .wall import event_wall

        event = resolve(makerspace_slug, public_token)
        require_feature(event.makerspace, SPONSORS)
        return Response({"results": event_wall(event)})

