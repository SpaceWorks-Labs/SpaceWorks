"""A provider webhook refused before its view ran, because the space has moved to another server.

The source gate holds the write boundary around the route, so the view that would verify the delivery is never
reached. The refusal stays exactly as it was; for a signed delivery this server's operator is also told.
"""

import logging

from apps.tenant_migration.locked_request import locked_api_response

logger = logging.getLogger(__name__)
PROVIDERS = {"stripe-webhook": "stripe", "razorpay-webhook": "razorpay"}


def reporting_locked_response(request, match, *args, **kwargs):
    if match.view_name in PROVIDERS and request.method == "POST":
        try:
            _report(request, PROVIDERS[match.view_name], match.kwargs.get("public_code"))
        except Exception as exc:  # reporting never changes the answer; the provider sends it again
            logger.warning("moved_space_money_report_failed", extra={"failure_type": type(exc).__name__})
    return locked_api_response(request, match, *args, **kwargs)


def _report(request, provider, public_code):
    from apps.makerspaces.lookup import get_makerspace_by_public_code
    from apps.payments.models import MakerspacePaymentSettings
    from apps.payments.providers import get_provider
    from apps.payments.resolution import razorpay_source
    from apps.payments.stripe_client import construct_event
    from apps.payments.unbooked_money import moved_away, razorpay_money, report_moved, stripe_money

    makerspace = get_makerspace_by_public_code(public_code, allow_archived=True)
    if makerspace is None or not moved_away(makerspace):
        return
    # Read only: `for_makerspace` would create a row, and a moved space takes no writes.
    row = MakerspacePaymentSettings.objects.filter(makerspace=makerspace).first()
    if row is None:
        return
    if provider == "stripe":
        money = stripe_money(construct_event(
            request.body, request.headers.get("Stripe-Signature", ""), row.get_stripe_webhook_secret()))
    else:
        source = razorpay_source(row)
        if source is None:
            return
        money = razorpay_money(get_provider("razorpay").verify_webhook(
            source, payload=request.body, headers=request.headers))
    report_moved(makerspace, money)
