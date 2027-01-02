"""Success and refusals for platform and takeover writes that had no route test (D11)."""

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.hosting_requests.models import HostingRequest
from apps.integrations.models_email import EmailLog
from apps.operations.models import ReportSchedule
from apps.space_controls.models import PlatformAnnouncement
from tests.accounts.reauth_helpers import session_token
from tests.admin_api.test_member_scope_b15 import World
from tests.managed_hosting.test_checkout_idempotent_845 import world  # noqa: F401  (fixture)
from tests.operations.test_b10_unit_scope_postgres import _open_everything
from tests.r2_superadmin_local.helpers import api, manager, member, space, superadmin

pytestmark = pytest.mark.django_db(transaction=True)


def _stale(user):
    """A signed-in browser session with no recent step-up."""
    from django.conf import settings

    origins = settings.PLATFORM_STAFF_ORIGINS
    client = APIClient(HTTP_HOST="localhost", **({"HTTP_ORIGIN": origins[0]} if user.is_superuser and origins else {}))
    client.force_authenticate(user, token=session_token(user))
    return client


def _audited():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


def _refused_below_superadmin(url, root, *, missing, body=None):
    lab = space("d11-plat")
    plain, staff = member(lab, "d11-plat-member"), manager(lab)  # granting a role is audited: before the count
    before = _audited()
    assert APIClient().post(url, body or {}, format="json").status_code in {401, 403}
    assert api(plain).post(url, body or {}, format="json").status_code == 403
    assert api(staff).post(url, body or {}, format="json").status_code == 403
    stale = _stale(root).post(url, body or {}, format="json")
    assert (stale.status_code, stale.data["code"]) == (403, "recent_reauth_required")
    if missing:
        assert api(root).post(missing, body or {}, format="json").status_code == 404
    assert _audited() == before


def test_announcement_retry_is_refused_below_superadmin_and_for_a_missing_notice():
    root = superadmin("d11-ann")
    row = PlatformAnnouncement.objects.create(title="Notice", body="Body", created_by=root, starts_at=timezone.now())
    name = "admin-platform-announcement-retry-email"
    _refused_below_superadmin(reverse(name, args=[row.pk]), root, missing=reverse(name, args=[row.pk + 999]))


def test_resend_link_is_refused_below_superadmin_and_for_a_missing_request(settings):
    settings.PUBLIC_SPACE_REQUESTS_ENABLED = True
    root = superadmin("d11-resend")
    row = HostingRequest.objects.create(space_name="D11", applicant_email="d11-resend@example.test",
                                        status=HostingRequest.Status.SUBMITTED, verified_at=timezone.now())
    name = "admin-platform-hosting-request-resend-link"
    _refused_below_superadmin(reverse(name, args=[row.pk]), root, missing=reverse(name, args=[row.pk + 999]))
    row.refresh_from_db()
    assert not row.access_token_digest


def _probe(monkeypatch, sent):
    from apps.admin_api import views_platform_email_test as view
    from apps.integrations import dispatch

    def send(**kwargs):
        sent.append(kwargs["to_email"])
        return EmailLog.objects.create(to_email=kwargs["to_email"], subject="t", status=EmailLog.Status.SENT)

    monkeypatch.setattr(view, "email_enabled", lambda: True)
    monkeypatch.setattr(view.PlatformEmailTestView, "throttle_classes", [])
    monkeypatch.setattr(dispatch, "dispatch_email", send)


def test_the_platform_mail_test_reaches_only_the_callers_address_and_is_audited(monkeypatch):
    sent = []
    _probe(monkeypatch, sent)
    root = superadmin("d11-mail")
    answer = api(root).post(reverse("admin-platform-email-test"), {"recipient": "x@evil.test"}, format="json")
    assert answer.data == {"accepted": True, "code": "provider_accepted"}
    assert sent == [root.email]
    assert AuditLog.objects.filter(action="email.transport_tested", actor=root).count() == 1


def test_the_platform_mail_test_is_refused_below_superadmin(monkeypatch):
    sent = []
    _probe(monkeypatch, sent)
    lab = space("d11-mail-lab")
    plain, staff = member(lab, "d11-mail-member"), manager(lab)
    before = _audited()
    url = reverse("admin-platform-email-test")
    assert APIClient().post(url).status_code in {401, 403}
    assert api(plain).post(url).status_code == 403
    assert api(staff).post(url).status_code == 403
    assert sent == [] and _audited() == before


def _extra_payment(world, monkeypatch):
    from apps.managed_hosting import billing, extra_payments, online

    _, invoice, _, _ = world
    root = superadmin("d11-extra")
    billing.record_payment(root, invoice.pk, method="cash", reference="R1", received_on=invoice.due_on)
    online.settle({"invoice_id": str(invoice.pk), "amount_minor": invoice.amount_minor,
                   "currency": invoice.currency, "reference": "pi_x", "method": "online_stripe"})
    send = []
    monkeypatch.setattr(extra_payments, "_send", lambda *_: send.append(1) or "done")
    return root, invoice, send


def test_an_extra_hosting_payment_is_refunded_over_the_route(world, monkeypatch):  # noqa: F811
    root, invoice, send = _extra_payment(world, monkeypatch)
    url = reverse("admin-platform-hosting-invoice-extra-refund", args=[invoice.pk])
    answer = api(root).post(url, {"reference": "pi_x"}, format="json")
    assert answer.status_code == 200, answer.data
    assert send == [1]
    assert AuditLog.objects.filter(action="managed_hosting.invoice_extra_payment_refunded", actor=root).count() == 1


def test_the_extra_refund_route_is_refused_without_authority_or_payment(world, monkeypatch):  # noqa: F811
    root, invoice, send = _extra_payment(world, monkeypatch)
    name = "admin-platform-hosting-invoice-extra-refund"
    _refused_below_superadmin(reverse(name, args=[invoice.pk]), root, missing=reverse(name, args=[invoice.pk + 999]),
                              body={"reference": "pi_x"})
    unknown = api(root).post(reverse(name, args=[invoice.pk]), {"reference": "pi_nope"}, format="json")
    assert unknown.status_code == 404
    assert send == []


def _ownerless_schedule(world):
    _open_everything(world.space)
    return ReportSchedule.objects.create(
        makerspace=world.space, report_key="cash-in-hand", cadence="daily", next_run_at=timezone.now(),
        created_by=None, recipient_emails=["auditor@example.test", "other@example.test"], is_active=False)


def test_a_whole_space_manager_takes_over_a_schedule_over_the_route():
    world_ = World("d11-take")
    schedule = _ownerless_schedule(world_)
    url = reverse("report-schedule-take-over", args=[schedule.pk])
    answer = api(world_.boss).post(url, {"recipient_emails": ["auditor@example.test"]}, format="json")
    assert answer.status_code == 200, answer.data
    schedule.refresh_from_db()
    assert (schedule.created_by_id, schedule.recipient_emails) == (world_.boss.pk, ["auditor@example.test"])
    assert AuditLog.objects.filter(action="report_schedule.taken_over", actor=world_.boss).count() == 1


def test_taking_over_a_schedule_is_refused_without_the_whole_space_right():
    world_ = World("d11-take-no")
    schedule = _ownerless_schedule(world_)
    away = space("d11-take-away")
    url = reverse("report-schedule-take-over", args=[schedule.pk])
    plain, outsider = member(world_.space, "d11-take-member"), manager(away)
    before = _audited()
    assert APIClient().post(url).status_code in {401, 403}
    assert api(plain).post(url).status_code == 404
    foreign = api(outsider)
    answer, missing = foreign.post(url), foreign.post(reverse("report-schedule-take-over", args=[schedule.pk + 999]))
    assert answer.status_code == 404
    assert (answer.status_code, answer.data) == (missing.status_code, missing.data)
    assert api(world_.lead).post(url).status_code in {403, 404}  # limited to one unit
    stale = _stale(world_.boss).post(url)
    assert (stale.status_code, stale.data["code"]) == (403, "recent_reauth_required")
    schedule.refresh_from_db()
    assert schedule.created_by_id is None and _audited() == before
