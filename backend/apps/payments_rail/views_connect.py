from django.utils.translation import gettext
import hmac
import logging

from cryptography.fernet import InvalidToken
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace, lock_related_makerspaces
from apps.accounts import rbac
from apps.admin_api.permissions import active_user
from apps.audit import services as audit
from apps.makerspaces.domain_verification import hosts_other_spaces
from apps.payments_rail.failure_log import log_provider_failure
from apps.payments_rail.views_connect_support import _PostExchangeRejected, _lock_callback_authority, _redirect
from apps.makerspaces.servability import is_servable
from apps.payments import account_change_notice
from apps.payments.connect import (
    account_has_pending_payments,
    deauthorize_account,
    exchange_oauth_code,
    fetch_account,
    oauth_state_is_latest,
    restrict_oauth_mapping,
    rollback_oauth_mapping,
    state_digest,
    update_account_status,
)
from apps.payments.models import (
    MakerspacePaymentSettings,
    PlatformStripeConnectSettings,
    StripeConnectOAuthState,
)
from apps.payments.services import apply_connect_webhook_event
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, permitted
from apps.payments.views import WEBHOOK_RESPONSES
from apps.payments.stripe_client import (
    PaymentsUnavailable,
    StripeWebhookSignatureError,
    construct_event,
)


logger = logging.getLogger(__name__)

def _revoke_previous(makerspace, actor, merchant, account_id):
    """Stripe is called after the commit, with no space or user lock. A failure or a crash leaves the old grant
    authorised but unused (no payment routes to it); it is logged and can be revoked in the Stripe dashboard."""
    if not account_id:
        return
    try:
        deauthorize_account(account_id)
        with transaction.atomic():  # outside the callback's transactions: admitted on its own
            lock_makerspace(makerspace.pk, role="write", no_key=True)
            audit.record(actor, "payments.connect_previous_authorization_revoked", makerspace=makerspace,
                         target=merchant, meta={"connect_account_id": account_id})
    except Exception as exc:  # never fails the onboarding that already committed
        log_provider_failure(logger, "stripe_connect_previous_revoke_failed", exc, makerspace_id=makerspace.pk)
        try:  # shown to the operator in the space's audit log
            with transaction.atomic():
                lock_makerspace(makerspace.pk, role="write", no_key=True)
                audit.record(actor, "payments.connect_previous_revoke_failed", makerspace=makerspace,
                             target=merchant, meta={"connect_account_id": account_id})
        except Exception:  # noqa: BLE001
            logger.exception("stripe_connect_previous_revoke_note_failed")


class StripeConnectCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ["get", "options"]

    @extend_schema(
        tags=["Payments"],
        summary="Complete Stripe Connect onboarding",
        auth=[],
        parameters=[
            OpenApiParameter("state", str, OpenApiParameter.QUERY, required=True),
            OpenApiParameter("code", str, OpenApiParameter.QUERY),
            OpenApiParameter("error", str, OpenApiParameter.QUERY),
        ],
        responses={302: OpenApiResponse(description="Redirect to trusted staff settings.")},
    )
    def get(self, request):
        if not hosts_other_spaces():
            raise Http404
        raw_state = request.query_params.get("state", "")
        digest = state_digest(raw_state)
        with transaction.atomic():
            # Retire an outstanding state even if its space archived after issuance.
            # The fresh servability check below still refuses the provider exchange.
            with permitted({ARCHIVED_SETTLEMENT}):
                oauth_state = (
                    lock_related_makerspaces(
                        StripeConnectOAuthState.objects.select_related("makerspace", "initiated_by")
                        .filter(state_digest=digest), role="write",
                    ).select_for_update(of=("self", "initiated_by")).first()
                )
            if not (
                oauth_state
                and hmac.compare_digest(oauth_state.state_digest, digest)
                and oauth_state.consumed_at is None
                and oauth_state.expires_at > timezone.now()
                and oauth_state_is_latest(oauth_state)
            ):
                return _redirect()
            oauth_state.consumed_at = timezone.now()
            oauth_state.save(update_fields=["consumed_at"])
            makerspace, actor = oauth_state.makerspace, oauth_state.initiated_by
            audit.record(
                actor,
                "payments.connect_callback_consumed",
                makerspace=makerspace,
                target=oauth_state,
            )
            if not (
                is_servable(makerspace)
                and active_user(actor)
                and rbac.can(
                    actor,
                    rbac.Action.MANAGE_MAKERSPACE,
                    makerspace.id,
                )
            ):
                return _redirect()

        if request.query_params.get("error") or not request.query_params.get("code"):
            return _redirect(makerspace)
        account_id = None
        mapping_persisted = False
        revoke_new_grant = False
        previous_mapping = {}
        try:
            account_id = exchange_oauth_code(request.query_params["code"])
            revoke_new_grant = not MakerspacePaymentSettings.objects.filter(
                connect_account_id=account_id
            ).exists()
            with transaction.atomic():
                makerspace, actor, authorized = _lock_callback_authority(
                    makerspace.id,
                    actor.id,
                )
                if not authorized or not oauth_state_is_latest(oauth_state):
                    raise _PostExchangeRejected
                merchant, _ = MakerspacePaymentSettings.objects.get_or_create(
                    makerspace=makerspace
                )
                if merchant.connect_account_id != account_id:
                    if merchant.connect_account_id and account_has_pending_payments(
                        merchant.connect_account_id
                    ):
                        raise _PostExchangeRejected
                    previous_mapping = {
                        "connect_account_id": merchant.connect_account_id,
                        "connect_account_assigned_at": merchant.connect_account_assigned_at,
                        "connect_status": merchant.connect_status,
                        "connect_charges_enabled": merchant.connect_charges_enabled,
                        "connect_payouts_enabled": merchant.connect_payouts_enabled,
                    }
                    merchant.connect_account_id = account_id
                    merchant.connect_account_assigned_at = timezone.now()
                    merchant.connect_status = MakerspacePaymentSettings.ConnectStatus.PENDING
                    merchant.connect_charges_enabled = False
                    merchant.connect_payouts_enabled = False
                    merchant.save(update_fields=list(previous_mapping))
                    audit.record(
                        actor,
                        "payments.connect_account_mapped",
                        makerspace=makerspace,
                        target=merchant,
                        meta={"provider": "stripe_connect"},
                    )
                    account_change_notice.space_account_changed(makerspace.pk, actor, "connect")
            mapping_persisted = True
            account = fetch_account(account_id)
            with transaction.atomic():
                makerspace, actor, authorized = _lock_callback_authority(
                    makerspace.id, actor.id
                )
                if not authorized or not oauth_state_is_latest(oauth_state):
                    raise _PostExchangeRejected
                merchant = MakerspacePaymentSettings.objects.select_for_update().get(
                    makerspace=makerspace, connect_account_id=account_id
                )
                merchant.connect_account_assigned_at = timezone.now()
                merchant.save(update_fields=["connect_account_assigned_at"])
                update_account_status(merchant, account)
                audit.record(
                    actor,
                    "payments.connect_onboarded",
                    makerspace=makerspace,
                    target=merchant,
                )
        except _PostExchangeRejected:
            if revoke_new_grant:
                rollback_oauth_mapping(
                    makerspace=makerspace,
                    actor=actor,
                    oauth_state=oauth_state,
                    account_id=account_id,
                    previous=previous_mapping,
                )
            return _redirect()
        except Exception as exc:
            log_provider_failure(logger, "stripe_connect_callback_failed", exc, makerspace_id=makerspace.pk)
            if account_id and not mapping_persisted and revoke_new_grant:
                try:
                    deauthorize_account(account_id)
                except Exception:
                    logger.exception("stripe_connect_orphan_revoke_failed")
            elif account_id and mapping_persisted:
                restrict_oauth_mapping(
                    makerspace=makerspace,
                    actor=actor,
                    oauth_state=oauth_state,
                    account_id=account_id,
                )
            return _redirect(makerspace)
        # Outside the try: nothing about the old grant may restrict the new, healthy account.
        _revoke_previous(makerspace, actor, merchant, previous_mapping.get("connect_account_id"))
        return _redirect(makerspace, "success")


class StripeConnectWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    # Signature-verified provider callback: exempt from the deployment baseline (336c), a 429
    # would only make the provider retry and delay settlement/delivery state.
    throttle_classes = []

    @extend_schema(
        tags=["Payments"],
        summary="Receive a platform Stripe Connect webhook",
        auth=[],
        request=None,
        # Same `{"detail"}` body and outcomes as the per-space webhooks; 404 here means
        # Stripe Connect is dormant (self-host).
        responses=WEBHOOK_RESPONSES,
    )
    def post(self, request):
        platform = PlatformStripeConnectSettings.load()
        # Audit 0.12.0: the #234 switch must not strand money Connect took; only a dormant platform 404s.
        if not hosts_other_spaces() and not platform.is_configured:
            return Response(
                {"detail": gettext("Not found.")}, status=status.HTTP_404_NOT_FOUND
            )
        try:
            event = construct_event(
                request.body,
                request.headers.get("Stripe-Signature", ""),
                platform.get_stripe_webhook_secret(),
            )
        except (ImproperlyConfigured, InvalidToken):
            logger.warning("stripe_connect_webhook_configuration_unavailable")
            return Response(
                {"detail": gettext("Invalid Stripe webhook signature.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except (StripeWebhookSignatureError, PaymentsUnavailable, ValueError):
            logger.warning("stripe_connect_webhook_rejected")
            return Response(
                {"detail": gettext("Invalid Stripe webhook signature.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        apply_connect_webhook_event(event)
        return Response({"detail": gettext("Verified.")})
