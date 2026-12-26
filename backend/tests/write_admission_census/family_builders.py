"""Build authorized commands using the existing domain flow fixtures."""

from datetime import timedelta
from uuid import uuid4

from django.urls import reverse
from django.utils import timezone

from tests.flows.route_enum import http_routes


PRESENCE_REQUESTS = {
    ("presence-start", "POST"): ({"duration_minutes": 60, "latitude": 0, "longitude": 0, "accuracy": 5}, 201),
    ("presence-end", "POST"): ({}, 200),
    ("presence-renew", "POST"): ({"duration_minutes": 120}, 200),
    ("presence-preferences", "PATCH"): ({"hide_on_display": True}, 200),
    ("admin-presence-my-screen-privacy", "PATCH"): ({"hidden_from_screens": True}, 200),
}

WATCH_MOUNTS = {
    ("path:/api/public/<makerspace_slug>/inventory/<pk>/watch/", "POST"): "public-inventory-watch",
    ("path:/api/public/<makerspace_slug>/inventory/<pk>/watch/", "DELETE"): "public-inventory-watch",
    ("path:/api/v1/public/<makerspace_slug>/inventory/<pk>/watch/", "POST"): "v1:public-inventory-watch",
}

PAYMENT_RAIL_CASES = {("member-payment-checkout", "POST"), ("member-payment-mobile-intent", "POST")}


def presence_request(key, _settings, _monkeypatch):
    from tests.notifications.routes_support_cx11b_g6 import world
    from tests.presence.routes_support_cx11b_g6 import seed

    name, _ = key
    staff = name == "admin-presence-my-screen-privacy"
    space, actor, *_ = world(False, staff=staff)
    seed(space, actor, session=name != "presence-start")
    kwargs = {"makerspace_id": space.pk} if staff else {"makerspace_slug": space.slug}
    body, status = PRESENCE_REQUESTS[key]
    return reverse(name, kwargs=kwargs), body, space, actor, status


def inventory_watch_request(key, _settings, _monkeypatch):
    from apps.inventory.models_watch import InventoryWatch
    from tests.inventory.test_watch_refusal_cx11b_prodfix3 import watch_world

    space, actor, product, *_ = watch_world(False)
    delete = key[1] == "DELETE"
    if delete:
        InventoryWatch.objects.create(makerspace=space, product=product, user=actor)
    path = reverse(WATCH_MOUNTS[key], kwargs={"makerspace_slug": space.slug, "pk": product.pk})
    return path, {}, space, actor, 204 if delete else 200


def resource_invite_request(key, _settings, _monkeypatch):
    name, _ = key
    if name == "booking-staff-invite-redeem":
        from apps.bookings.services_staff_grants import create_invite
        from tests.bookings.staff_grant_helpers import grant_fixture

        space, manager, actor, resource, grant, _member = grant_fixture()
        grant.delete()
        _, token = create_invite(resource, actor=manager, permissions=["check_in"], email=actor.email)
    else:
        from tests.events.test_staff_grant_invites import invite_fixture

        space, _manager, actor, _event, _invite, token = invite_fixture()
    return reverse(name), {"token": token}, space, actor, 200


def member_details_request(_key, _settings, _monkeypatch):
    from tests.member_answers.helpers import details_url, make_world

    space, _, actor, _ = make_world("admission-details")
    return details_url(space), {"answers": {"why": "I want to learn woodworking."}}, space, actor, 200


def personal_token_request(key, _settings, _monkeypatch):
    from apps.apiclients.models_tokens import PersonalAccessToken
    from tests.api_r2.test_person_credentials import _manager
    from tests.return_helpers import make_space

    name, method = key
    space = make_space("admission-personal-token")
    actor = _manager(space)
    if method == "DELETE":
        token, _ = PersonalAccessToken.issue(user=actor, name="Staff sync", scopes=["staff:read"],
                                             makerspace=space, days=30, mfa_claims={})
        return reverse(name, args=[token.pk]), {}, space, actor, 204
    return reverse(name), {"name": "Staff sync", "scopes": ["staff:read"], "makerspace": space.pk}, space, actor, 201


def oauth_consent_request(key, _settings, _monkeypatch):
    from tests.api_r2.test_person_credentials import _person, _query, _register
    from tests.return_helpers import make_space

    space = make_space("admission-oauth")
    registered = _register(space)
    assert (registered.status_code, registered.json().get("code")) == (201, None), registered.data
    _, query = _query(registered.json())
    actor = _person("admission-oauth-person")
    return f"{reverse(key[0])}?{query}", {"allow": True}, space, actor, 200


def oauth_revoke_request(key, _settings, _monkeypatch):
    from apps.apiclients.models_tokens import OAuthAppRegistration, OAuthConsent
    from tests.api_r2.test_person_credentials import _person, _register
    from tests.return_helpers import make_space

    space = make_space("admission-oauth-revoke")
    registered = _register(space)
    assert (registered.status_code, registered.json().get("code")) == (201, None)
    app = OAuthAppRegistration.objects.get(makerspace=space)
    actor = _person("admission-oauth-revoker")
    OAuthConsent.objects.create(user=actor, application=app.application, scopes=["account:read"])
    return reverse(key[0], args=[app.application_id]), {}, space, actor, 204


def slack_return_request(key, settings, monkeypatch):
    from unittest.mock import Mock

    from cryptography.fernet import Fernet
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.integrations.notification_slack_oauth import install_challenge, state_for
    from tests.census.switches_census_D13 import world
    from tests.return_helpers import make_member

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    settings.NOTIFICATION_SLACK_REDIRECT_URI = "https://console.example/slack/oauth/callback"
    space = world("admission-slack-return", {"notifications", "slack"})
    actor = make_member("admission-slack-installer", space)
    config = ChannelConfiguration(makerspace=space, channel="slack", provider="slack", enabled=True)
    config.set_credentials({"client_id": "app-id"})
    config.save()
    challenge, code = install_challenge(actor, config)
    monkeypatch.setattr("apps.integrations.notification_slack.api", Mock(return_value={
        "ok": True, "access_token": "xoxb-new", "team": {"id": "T123"},
    }))
    data = {"state": state_for(challenge, code, purpose="install"), "code": "provider-code"}
    return reverse(key[0], args=[space.pk]), data, space, None, 200


def _mounted_path(key, **kwargs):
    return reverse(http_routes()[key]["name"], kwargs=kwargs)


def personal_notification_request(key, _settings, _monkeypatch):
    from apps.notifications.models_inbox import MemberNotificationPreference, NotificationInboxRow
    from apps.notifications.models_notices import SpaceNotice
    from tests.notifications.routes_support_cx11b_g6 import world

    name, _ = key
    space, actor, *_ = world(False)
    kwargs, body, status = {"makerspace_id": space.pk}, {}, 200
    if name == "member-preferences":
        preference = {"feature": "hardware_requests", "channel": "email"}
        MemberNotificationPreference.objects.create(makerspace=space, user=actor, enabled=False, **preference)
        # Switching a message on: switching it off is a personal right that a read-only space still allows.
        body = {**preference, "enabled": True}
    elif name == "member-space-notice-dismiss":
        notice = SpaceNotice.objects.create(makerspace=space, title="Workshop hours", starts_at=timezone.now())
        kwargs["pk"], status = notice.pk, 204
    else:
        row = NotificationInboxRow.objects.create(makerspace=space, user=actor, feature="hardware_requests",
            event="issued", event_key=uuid4(), audience="member", title="Loan issued")
        if name == "inbox-snooze":
            kwargs["pk"] = row.pk
            body = {"until": (timezone.now() + timedelta(hours=2)).isoformat()}
    return _mounted_path(key, **kwargs), body, space, actor, status


def browser_alert_request(key, settings, _monkeypatch):
    from apps.notifications.browser_alerts import endpoint_hash
    from apps.notifications.models_browser_alerts import BrowserAlertSubscription
    from tests.notifications.routes_support_cx11b_g6 import world
    from tests.notifications.test_browser_routes_cx11b_g6 import ENDPOINT, vapid

    vapid(settings)
    space, actor, *_ = world(False)
    body = {"endpoint": ENDPOINT, "keys": {"p256dh": "c" * 87, "auth": "d" * 22}}
    if key[1] == "DELETE":
        row = BrowserAlertSubscription(makerspace=space, user=actor, endpoint_sha256=endpoint_hash(ENDPOINT),
                                       p256dh=body["keys"]["p256dh"])
        row.set_secrets(ENDPOINT, body["keys"]["auth"])
        row.save()
    return _mounted_path(key, makerspace_id=space.pk), body, space, actor, 200


def firebase_request(key, _settings, monkeypatch):
    from apps.integrations.models_push import PlatformPushSettings
    from apps.notifications import browser_firebase_challenge as proof
    from apps.notifications.models_browser_firebase import BrowserFirebaseInstallation, BrowserFirebaseRegistration
    from tests.notifications.routes_support_cx11b_g6 import world
    from tests.notifications.test_browser_firebase_config import config, credential
    from tests.notifications.test_browser_routes_cx11b_g6 import FID

    space, actor, *_ = world(False)
    name, method = key
    project, challenge = "example-project", str(uuid4())
    body = {"project_id": project, "fid": FID}
    if method == "DELETE":
        identity = proof._mac("fid", project, FID)
        BrowserFirebaseInstallation.objects.create(user=actor, fid_hmac=identity)
        row = BrowserFirebaseRegistration(makerspace=space, user=actor, project_id=project,
                                          fid_hmac=identity, active=True)
        row.set_fid(FID)
        row.save()
    else:
        platform = PlatformPushSettings.objects.create(pk=1, firebase_web_config=config())
        platform.set_fcm_service_account(credential(project))
        platform.save(update_fields=["fcm_service_account"])
        deliveries = []
        monkeypatch.setattr(proof, "send_challenge",
                            lambda _settings, _project, _fid, _challenge, nonce: deliveries.append(nonce))
        if name == "browser-firebase-confirm":
            proof.begin(actor=actor, space=space, project=project, fid=FID, challenge=challenge, push_settings=platform)
            body.update(challenge=challenge, nonce=deliveries.pop())
        else:
            body["challenge_id"] = challenge
    return _mounted_path(key, makerspace_id=space.pk), body, space, actor, 204 if method == "DELETE" else 200


def shop_checkout_request(key, _settings, monkeypatch):
    from apps.shop import checkout, checkout_restart, gates
    from apps.shop.notices import status_token
    from tests.shop.helpers import line
    from tests.shop.route_fixtures_cx11b_g5 import seed

    s = seed(False)
    name, _ = key
    basket = {"lines": [line(s.variant)]}
    if name == "member-shop-order-cancel":
        buyer = checkout.Buyer(s.buyer, "Buyer", "buyer@example.test", s.buyer)
        order, _ = checkout.place_online_order(s.space, buyer, basket)
        kwargs = {"pk": order.pk}
    else:
        for module in (checkout, checkout_restart, gates):
            monkeypatch.setattr(module, "online_rail", lambda _space: True)
        buyer = checkout.Buyer(None, "Guest", "guest@example.test", s.actor)
        order, payment = checkout.place_online_order(s.space, buyer, basket)
        # The real hosted checkout writer can reuse this URL without a network call.
        payment.checkout_url = "https://pay.example.test/admission-shop"
        payment.save(update_fields=["checkout_url"])
        kwargs = {"makerspace_slug": s.space.slug, "token": status_token(order)}
    return reverse(name, kwargs=kwargs), {}, s.space, s.buyer, 200


def payment_rail_request(key, monkeypatch):
    from tests.payments.ledger_fixtures_cx11b_g5 import seed
    from tests.payments_rail.ports_cx11b_g5 import configure

    name, _ = key
    s = seed(native=name == "member-payment-mobile-intent")
    configure(s, monkeypatch)
    path = reverse(name, kwargs={"makerspace_id": s.space.pk, "payment_id": s.payment.pk})
    return s.payer, path, s.payment.makerspace_id, s.payer_client


def member_loan_request(key, settings, _monkeypatch):
    name, _ = key
    route = f"hardware_requests:{name}"
    if name == "member-loan-renew":
        from tests.hardware_requests.loan_policy_helpers import setup_loan

        settings.CLOUD_TASK_PROFILE = "brokerless"
        space, actor, _, _, loan, _, _ = setup_loan("admission-loan-renewal")
        return reverse(route, kwargs={"makerspace_id": space.pk, "pk": loan.pk}), {}, space, actor, 200

    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.payments.account_helpers import make_payer
    from tests.return_helpers import make_product

    space = live_space("admission-loan-waitlist", MODULE_KEYS)
    actor = make_payer("admission-waiting-borrower", space)
    product = make_product(space, total_quantity=1, available_quantity=0, issued_quantity=1)
    return reverse(route, kwargs={"makerspace_id": space.pk}), {"product_id": product.pk}, space, actor, 201


FAMILY_BUILDERS = {
    **dict.fromkeys(PRESENCE_REQUESTS, presence_request),
    **dict.fromkeys(WATCH_MOUNTS, inventory_watch_request),
    ("booking-staff-invite-redeem", "POST"): resource_invite_request,
    ("event-staff-invite-redeem", "POST"): resource_invite_request,
    ("member-details", "PUT"): member_details_request,
    ("auth-access-tokens", "POST"): personal_token_request,
    ("auth-access-token-revoke", "DELETE"): personal_token_request,
    ("auth-oauth-consent", "POST"): oauth_consent_request,
    ("auth-connected-app-revoke", "DELETE"): oauth_revoke_request,
    ("notification-slack-oauth", "GET"): slack_return_request,
    ("inbox-read-all", "POST"): personal_notification_request,
    ("inbox-snooze", "POST"): personal_notification_request,
    ("member-preferences", "PATCH"): personal_notification_request,
    ("member-space-notice-dismiss", "POST"): personal_notification_request,
    ("browser-alert-subscriptions", "POST"): browser_alert_request,
    ("browser-alert-subscriptions", "DELETE"): browser_alert_request,
    ("browser-firebase-challenge", "POST"): firebase_request,
    ("browser-firebase-challenge", "DELETE"): firebase_request,
    ("browser-firebase-confirm", "POST"): firebase_request,
    ("member-shop-order-cancel", "POST"): shop_checkout_request,
    ("public-shop-order-checkout", "POST"): shop_checkout_request,
    ("member-loan-renew", "POST"): member_loan_request,
    ("member-loan-waitlist", "POST"): member_loan_request,
}
