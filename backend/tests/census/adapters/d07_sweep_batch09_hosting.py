"""Hosted plans, open invoices and issued invitations for the home role control."""
from datetime import timedelta
from uuid import uuid4


INVITATIONS = "admin-makerspace-hosting-invitations"
INVITE_CANCEL = ("admin-makerspace-hosting-invitation-cancel", "POST")
INVOICES = "admin-makerspace-hosting-invoices"
CHECKOUT = ("admin-makerspace-hosting-invoice-checkout", "POST")
PLAN = ("admin-makerspace-hosting-plan", "GET")
SUBDOMAIN = ("admin-makerspace-subdomain-request", "GET")
SUBDOMAIN_CREATE = ("admin-makerspace-subdomain-request", "POST")  # 1273 lane 5: self-host refuses a subdomain with 400, so it runs on a platform suffix
ONBOARD = ("admin-makerspace-payment-connect-onboard", "POST")  # 1273 lane 5: 404 until the deployment hosts other spaces and Connect is configured
INVITE_CASES = {(INVITATIONS, "GET"), (INVITATIONS, "POST"), INVITE_CANCEL}
BILLING_CASES = {(INVOICES, "GET"), (INVOICES, "PATCH"), CHECKOUT, PLAN}
CASES = INVITE_CASES | BILLING_CASES | {SUBDOMAIN, SUBDOMAIN_CREATE, ONBOARD}
BASE_URL = "https://hosting.example.test"
CHECKOUT_URL = "https://checkout.example.test/d07-hosting"
STRIPE_KEY = "sk_test_d07_hosting_fixture"
INVITE_NAME = "D07 invited workshop"


def configure(case, settings):
    # 1290 sweep: turn on the deployment prerequisites only for these home controls; backend/apps/hosting_requests/availability.py:22-38 and backend/apps/managed_hosting/availability.py:35-49
    if case in INVITE_CASES | BILLING_CASES:
        settings.MANAGED_PLANS_ENABLED = True
        settings.PUBLIC_APP_BASE_URL = BASE_URL
    if case in INVITE_CASES:
        settings.EMAIL_PROVIDER = ""
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        settings.DEBUG = True
        # the invitation mailer reads the platform email singleton; create it before the write detector starts
        from apps.integrations.models_email import PlatformEmailSettings
        PlatformEmailSettings.load()
    if case == CHECKOUT:
        settings.MANAGED_BILLING_ONLINE_ENABLED = True
    if case == ONBOARD:  # backend/apps/admin_api/views_payment_settings.py:123-127 (hosts_other_spaces) and apps/payments/connect.py:48-52
        settings.PLATFORM_DOMAIN_SUFFIX = ".d07.example.test"
        settings.STRIPE_CONNECT_REDIRECT_URI = "https://hosting.example.test/connect/return"
    if case == SUBDOMAIN_CREATE:  # backend/apps/admin_api/views_subdomain_requests.py:80-81 (domain_verification.is_self_host)
        settings.PLATFORM_DOMAIN_SUFFIX = ".d07.example.test"


def billing_command(case, world):
    # 1290 sweep: use platform writers to assign a hosted plan or issue an open invoice; backend/apps/managed_hosting/plans.py:51-98 and billing.py:39-68
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.managed_hosting import billing, hosting_type, plans
    from apps.managed_hosting.models import PlatformHostingBillingSettings

    operator = User.objects.create_superuser(username=f"d07-hosting-{uuid4().hex[:10]}")
    hosting_type.set_type(operator, world.space, hosting_type.HOSTED)
    if case == PLAN:
        plan = plans.save_plan(operator, {"key": "d07-starter", "name": "D07 Starter", "limits": {}})
        plans.assign(operator, world.space.pk, plan.pk)
        return {}, None, plan
    invoice = billing.create_invoice(operator, {"makerspace_id": world.space.pk, "description": "D07 workshop invoice",
        "amount_minor": 3100, "currency": "USD", "due_on": timezone.localdate() + timedelta(days=14)})
    if case == CHECKOUT:
        # 1290 sweep: keep the real provider selection and invoice state transition; backend/apps/managed_hosting/online.py:73-124,189-205
        platform = PlatformHostingBillingSettings.load()
        platform.provider = "stripe"
        platform.set_secret("stripe_secret_key", STRIPE_KEY)
        platform.set_secret("stripe_webhook_secret", "whsec_d07_hosting")  # no page opens without it (decision 2274)
        platform.save()
        return {"invoice_id": invoice.pk}, None, invoice
    body = {"invoice_id": invoice.pk, "billing_contact_ids": [world.actor.pk]} if case[1] == "PATCH" else None
    return {}, body, invoice


def command(case, world):
    if case in BILLING_CASES:
        return billing_command(case, world)
    if case == ONBOARD:
        from apps.payments.models import PlatformStripeConnectSettings

        platform = PlatformStripeConnectSettings.load()
        platform.set_stripe_secret_key("sk_test_d07_connect")
        platform.set_stripe_webhook_secret("whsec_d07_connect")
        platform.stripe_connect_client_id = "ca_d07_connect"
        platform.save()
        return {}, None, None
    if case == SUBDOMAIN_CREATE:
        return {}, {"requested_label": "d07-newlabel"}, None
    if case == SUBDOMAIN:
        # 1290 sweep: list a pending request belonging to the home space; backend/apps/admin_api/views_subdomain_requests.py:40-47,105-111
        from apps.makerspaces.models import SubdomainRequest

        row = SubdomainRequest.objects.create(makerspace=world.space, requested_by=world.actor,
                                             requested_label="d07-workshop")
        return {}, None, row

    # 1290 sweep: create the addressed invitation through the same service used by the HTTP writer; backend/apps/hosting_requests/views_staff.py:46-53,62-86
    from apps.hosting_requests.workflow import create_invitation

    body = {"invitee_email": "d07-invite@example.test", "space_name": INVITE_NAME}
    if case == (INVITATIONS, "POST"):
        return {}, body, INVITE_NAME
    row, _, _ = create_invitation(world.actor, makerspace_id=world.space.pk, **body)
    return {"pk": row.pk} if case == INVITE_CANCEL else {}, None, row


def checkout_provider(**kwargs):
    # 1290 sweep: verify invoice identity, amount and test credentials at the Stripe SDK boundary; backend/apps/managed_hosting/online.py:189-205
    assert kwargs["api_key"] == STRIPE_KEY and kwargs["mode"] == "payment"
    assert kwargs["client_reference_id"] == kwargs["metadata"]["hosting_invoice_id"]
    price = kwargs["line_items"][0]["price_data"]
    assert (price["currency"], price["unit_amount"]) == ("usd", 3100)
    return {"id": "cs_test_d07_hosting", "url": CHECKOUT_URL}


def assert_control(case, prepared, response, witness):
    # 1290 sweep: check the specific hosted plan, invoice or invitation and its exact state; backend/apps/managed_hosting/views_space.py:42-84 and backend/apps/hosting_requests/views_staff.py:46-86
    data = response.data
    if case == PLAN:
        assert data["hosted"] is True and data["plan"]["key"] == witness.key
    elif case == CHECKOUT:
        assert prepared.bindings["invoice_id"] == witness.pk and data == {"url": CHECKOUT_URL}
    elif case == (INVOICES, "GET"):
        assert (witness.pk, witness.number) in {(row["id"], row["number"]) for row in data["results"]}
    elif case == (INVOICES, "PATCH"):
        assert (data["id"], data["billing_contact_ids"]) == (witness.pk, prepared.body["billing_contact_ids"])
    elif case == (INVITATIONS, "POST"):
        assert (data["space_name"], data["status"]) == (witness, "invited")
        assert data["invite_url"].startswith(BASE_URL + "/") and response["Cache-Control"] == "no-store"
        assert "invitee_email" not in data and "applicant_email" not in data
    elif case == INVITE_CANCEL:
        assert (data["id"], data["status"]) == (witness.pk, "withdrawn")
    elif case == ONBOARD:
        assert data["authorize_url"].startswith("https://connect.stripe.com/oauth/authorize?") and "ca_d07_connect" in data["authorize_url"]
    elif case == SUBDOMAIN_CREATE:
        assert data["requested_label"] == "d07-newlabel" and response.status_code == 201
    else:
        assert witness.pk in {row["id"] for row in data["results"]}
