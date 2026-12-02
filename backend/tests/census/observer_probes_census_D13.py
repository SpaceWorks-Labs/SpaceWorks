"""Exact supplemental observations for D13 independence checks.

Routeless modules use their real consumers. These observations do not discharge
the separate per-reader coverage guard, and never manufacture an HTTP response.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

SERVICE_MODULES = frozenset({"email", "mobile", "member_accounts", "discord", "slack", "mattermost", "webhook"})
HTTP_MODULES = frozenset({"payments", "event_reimbursements"})


def assert_service(space, module, *, on):
    if module == "email":
        from apps.integrations.dispatch_outbox import email_skip_reason
        # Optional mail is held while mandatory recovery still has a route.
        optional = email_skip_reason(space, "d13@example.test", stream="api_access", event="access_requested")
        mandatory = email_skip_reason(space, "d13@example.test", stream="account", event="password_reset")
        assert (optional, mandatory) == (("" if on else "Email is disabled for this makerspace."), "")
    elif module == "member_accounts":
        from apps.makerspaces.request_access import effective_policy
        expected = "members" if "membership" in space.enabled_modules else "accounts"
        assert effective_policy(space) == (expected if on else "contact")
    elif module == "mobile":
        from apps.makerspaces.reports_community import build_community_engagement
        rows = [row for row in build_community_engagement(space.pk).records if row["module_key"] == "mobile"]
        assert rows == [{"period": None, "module_key": "mobile", "enabled": on, "activations": 0,
                        "revocations": 0, "active_accounts": 0, "approved_apps": 0,
                        "active_grants": 0, "revoked_grants": 0, "reuse_detected": 0}]
    else:
        from apps.integrations.dispatch_channels import dispatch_channel
        # With no credentials the admitted dispatcher records a terminal failure;
        # removing the module must record the distinct module-off skip instead.
        logs = dispatch_channel(makerspace=space, channel=module, feature="api_access",
                                event="access_requested", text_body="D13 channel admission", sync=True)
        assert len(logs) == 1
        log = logs[0]
        log.refresh_from_db()
        assert (log.makerspace_id, log.channel, log.destination_id, log.attempts, log.status, log.error) == (
            space.pk, module, None, 0, "failed" if on else "skipped",
            "notification_channel_not_configured" if on else "notification_channel_module_disabled")


def http_probe(space, module, sequence):
    if module == "payments":
        from apps.accounts.models import User
        from apps.hardware_requests.models import HardwareRequest
        from apps.payments.models import Payment
        from tests.modules.test_module_contract_matrix import _client
        owner = User.objects.create_user(username=f"d13-debt-{space.pk}-{sequence}")
        loan = HardwareRequest.objects.create(makerspace=space, requester=owner,
            requester_username=owner.username, status=HardwareRequest.Status.DRAFT)
        payment = Payment.objects.create(makerspace=space, member=owner, created_by=owner,
            subject_type=Payment.SubjectType.LOAN_DEPOSIT, subject_id=loan.pk,
            amount="1.00", currency="usd", status=Payment.Status.PENDING,
            checkout_url="https://checkout.example.test/d13-retained")
        stored = Payment.objects.filter(pk=payment.pk).values().get()
        # Reusing an already issued hosted page requires no credential or provider
        # call, but still passes the real rail-module gate before revealing it.
        response = _client(owner).post(reverse("member-payment-checkout", args=[space.pk, payment.pk]), {}, format="json")
        assert Payment.objects.filter(pk=payment.pk).values().get() == stored
        if response.status_code == 200:
            assert response.data == {"checkout_url": "https://checkout.example.test/d13-retained"}
        return response
    from apps.events.models import Event
    event = Event.objects.create(makerspace=space, title="D13 reimbursement admission",
        starts_at=timezone.now() + timedelta(days=2), ends_at=timezone.now() + timedelta(days=3))
    response = space._d13_settings_client.get(reverse("admin-event-reimbursement-programme", args=[event.pk]))
    if response.status_code == 200:
        assert response.data == {"initialized": False}
    return response
