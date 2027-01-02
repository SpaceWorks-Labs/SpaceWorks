"""GAP-MEMBER3C (1150, 1169): the six `/control/` archive-request and subdomain-request actions over HTTP.

Allowed rows change state and write exactly one audit row; refused rows (not pending, short note, label already taken)
change nothing and write nothing. Every action is superuser-only: anonymous is sent to the control login (302), a plain
member and a Space Manager of the very space are answered exactly 403, and no table moves.
"""
import pytest
from django.utils import timezone
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, MakerspaceArchiveRequest, SubdomainRequest
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.return_helpers import make_member, make_space, make_user

pytestmark = pytest.mark.django_db
SPACE_LIST = "admin:makerspaces_makerspace_changelist"
ARCHIVE_LIST = "admin:makerspaces_makerspacearchiverequest_changelist"
SUBDOMAIN_LIST = "admin:makerspaces_subdomainrequest_changelist"


def _operator(name="gm3y-ctl-root"):
    user = make_user(name, role=User.Role.SUPERADMIN, access_status=User.AccessStatus.ACTIVE, is_staff=True, is_superuser=True)
    client = Client(HTTP_HOST="localhost")
    force_recent_control_login(client, user)
    return client


def _post(client, url_name, action, rows, **extra):
    data = {"action": action, ACTION_CHECKBOX_NAME: [str(r.pk) for r in rows], "index": "0", "control_confirmed": "yes", **extra}
    response = client.post(reverse(url_name), data)
    return response, [str(m) for m in get_messages(response.wsgi_request)]


def _pending(slug, status=MakerspaceArchiveRequest.Status.PENDING):
    space = make_space(slug)
    asker = make_member(slug + "-asker", space)
    closed = {} if status == MakerspaceArchiveRequest.Status.PENDING else {"resolved_by": asker, "resolved_at": timezone.now(), "resolution_note": "Decided earlier"}
    return space, MakerspaceArchiveRequest.objects.create(makerspace=space, requested_by=asker, reason="Closing the space",
                                                          status=status, **closed)


def _audits(prefix):
    return AuditLog.objects.filter(action__startswith=prefix).count()


def test_approve_archive_requests_archives_only_the_space_with_a_pending_request_and_a_repeat_changes_nothing():
    client = _operator()
    space, pending = _pending("gm3y-arch-a")
    bare = make_space("gm3y-arch-bare")
    declined_space, declined = _pending("gm3y-arch-declined", MakerspaceArchiveRequest.Status.DECLINED)
    rows = [space, bare, declined_space]
    ask, _ = _post(client, SPACE_LIST, "approve_archive_requests", rows)
    assert ask.status_code == 200 and ask.templates[0].name == "admin/makerspaces/lifecycle_review_confirmation.html"
    assert not Makerspace.objects.filter(pk__in=[s.pk for s in rows], archived_at__isnull=False).exists()
    _, messages = _post(client, SPACE_LIST, "approve_archive_requests", rows, confirm_review="1")
    assert [m for m in messages if m.startswith("Resolved")] == [f"Resolved archive request {pending.pk}."]
    for row in (space, bare, declined_space):
        row.refresh_from_db()
    assert space.archived_at is not None and bare.archived_at is None and declined_space.archived_at is None
    pending.refresh_from_db()
    declined.refresh_from_db()
    assert pending.status == "approved" and declined.status == "declined"
    assert _audits("makerspace.archive_request_approved") == 1
    _post(client, SPACE_LIST, "approve_archive_requests", rows, confirm_review="1")
    pending.refresh_from_db()
    assert pending.status == "approved" and _audits("makerspace.archive_request_approved") == 1


def test_decline_archive_requests_needs_a_note_keeps_the_space_and_resolves_once():
    client = _operator("gm3y-ctl-root-decline")
    space, pending = _pending("gm3y-decl-a")
    _, messages = _post(client, SPACE_LIST, "decline_archive_requests", [space], confirm_review="1", resolution_note="  ")
    assert any(m.startswith(f"Request {pending.pk}: ") and "Explain why the request was declined." in m for m in messages)
    pending.refresh_from_db()
    assert pending.status == "pending" and _audits("makerspace.archive_request_declined") == 0
    _, messages = _post(client, SPACE_LIST, "decline_archive_requests", [space], confirm_review="1", resolution_note="Keep open")
    assert [m for m in messages if m.startswith("Resolved")] == [f"Resolved archive request {pending.pk}."]
    pending.refresh_from_db()
    space.refresh_from_db()
    assert (pending.status, pending.resolution_note, space.archived_at) == ("declined", "Keep open", None)
    assert _audits("makerspace.archive_request_declined") == 1
    _post(client, SPACE_LIST, "decline_archive_requests", [space], confirm_review="1", resolution_note="Again")
    assert _audits("makerspace.archive_request_declined") == 1


def test_approve_selected_archives_a_pending_request_and_refuses_one_that_is_already_decided():
    client = _operator("gm3y-ctl-root-asel")
    space, pending = _pending("gm3y-asel-a")
    done_space, done = _pending("gm3y-asel-done", MakerspaceArchiveRequest.Status.WITHDRAWN)
    ask, _ = _post(client, ARCHIVE_LIST, "approve_selected", [pending, done])
    assert ask.status_code == 200 and ask.templates[0].name == "admin/makerspaces/archive_request_approve_confirmation.html"
    assert Makerspace.objects.filter(archived_at__isnull=False).count() == 0
    _, messages = _post(client, ARCHIVE_LIST, "approve_selected", [pending, done], confirm_archive_requests="1")
    assert f"{done.pk}: Only a pending archive request can make this transition." in messages
    assert "Approved 1 archive request(s)." in messages
    for row in (space, done_space, pending, done):
        row.refresh_from_db()
    assert space.archived_at is not None and done_space.archived_at is None
    assert (pending.status, done.status) == ("approved", "withdrawn")
    assert _audits("makerspace.archive_request_approved") == 1


def test_decline_selected_needs_a_note_and_refuses_a_request_that_is_already_decided():
    client = _operator("gm3y-ctl-root-dsel")
    space, pending = _pending("gm3y-dsel-a")
    done_space, done = _pending("gm3y-dsel-done", MakerspaceArchiveRequest.Status.APPROVED)
    ask, _ = _post(client, ARCHIVE_LIST, "decline_selected", [pending])
    assert ask.status_code == 200 and "Resolution note" in ask.content.decode()
    _, messages = _post(client, ARCHIVE_LIST, "decline_selected", [pending], confirm_decline="1", resolution_note="")
    assert any(m.startswith(f"{pending.pk}: ") and "Explain why the request was declined." in m for m in messages)
    pending.refresh_from_db()
    assert pending.status == "pending" and _audits("makerspace.archive_request_declined") == 0
    _, messages = _post(client, ARCHIVE_LIST, "decline_selected", [pending, done], confirm_decline="1", resolution_note="Stay")
    assert f"{done.pk}: Only a pending archive request can make this transition." in messages
    assert "Declined 1 archive request(s)." in messages
    pending.refresh_from_db()
    done.refresh_from_db()
    assert (pending.status, done.status) == ("declined", "approved") and _audits("makerspace.archive_request_declined") == 1


def _label(slug, label, **space_fields):
    space = make_space(slug)
    if space_fields:
        Makerspace.objects.filter(pk=space.pk).update(**space_fields)
    return space, SubdomainRequest.objects.create(makerspace=space, requested_label=label, requested_by=make_member(slug + "-m", space))


def test_approve_and_provision_provisions_a_pending_label_and_skips_a_decided_request(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    client = _operator("gm3y-ctl-root-sub")
    space, fresh = _label("gm3y-sub-a", "gm3yalpha")
    done_space, done = _label("gm3y-sub-done", "gm3ydone")
    SubdomainRequest.objects.filter(pk=done.pk).update(status=SubdomainRequest.Status.REJECTED)
    _, messages = _post(client, SUBDOMAIN_LIST, "approve_and_provision", [fresh, done])
    assert "Approved 1, skipped 1." in messages
    for row in (space, done_space, fresh, done):
        row.refresh_from_db()
    assert space.frontend_domain == "gm3yalpha.space-works.tech" and not (done_space.frontend_domain or "").endswith(".space-works.tech")
    assert (fresh.status, done.status) == ("approved", "rejected")
    assert _audits("makerspace.subdomain_request_approved") == 1
    _, messages = _post(client, SUBDOMAIN_LIST, "approve_and_provision", [fresh])
    assert "Approved 0, skipped 1." in messages and _audits("makerspace.subdomain_request_approved") == 1


def test_approve_and_provision_refuses_a_reserved_label_and_leaves_the_request_pending(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.tech"
    client = _operator("gm3y-ctl-root-res")
    space, row = _label("gm3y-sub-res", "admin")
    _, messages = _post(client, SUBDOMAIN_LIST, "approve_and_provision", [row])
    assert f"{row.pk}: This subdomain label is reserved." in messages and "Approved 0, skipped 0." in messages
    row.refresh_from_db()
    space.refresh_from_db()
    assert row.status == "pending" and not (space.frontend_domain or "").endswith(".space-works.tech")
    assert _audits("makerspace.subdomain_request_approved") == 0


def test_reject_selected_rejects_a_pending_request_once_and_skips_a_decided_one():
    client = _operator("gm3y-ctl-root-rej")
    space, fresh = _label("gm3y-rej-a", "gm3yrej")
    done_space, done = _label("gm3y-rej-done", "gm3yrejdone")
    SubdomainRequest.objects.filter(pk=done.pk).update(status=SubdomainRequest.Status.APPROVED)
    _, messages = _post(client, SUBDOMAIN_LIST, "reject_selected", [fresh, done])
    assert "Rejected 1." in messages
    fresh.refresh_from_db()
    done.refresh_from_db()
    assert (fresh.status, done.status) == ("rejected", "approved") and _audits("makerspace.subdomain_request_rejected") == 1
    _, messages = _post(client, SUBDOMAIN_LIST, "reject_selected", [fresh, done])
    assert "Rejected 0." in messages and _audits("makerspace.subdomain_request_rejected") == 1


ACTIONS = (("approve_archive_requests", SPACE_LIST, {"confirm_review": "1"}),
           ("decline_archive_requests", SPACE_LIST, {"confirm_review": "1", "resolution_note": "No"}),
           ("approve_selected", ARCHIVE_LIST, {"confirm_archive_requests": "1"}),
           ("decline_selected", ARCHIVE_LIST, {"confirm_decline": "1", "resolution_note": "No"}),
           ("approve_and_provision", SUBDOMAIN_LIST, {}), ("reject_selected", SUBDOMAIN_LIST, {}))


def _snapshot():
    return (list(Makerspace.objects.order_by("pk").values("pk", "archived_at", "frontend_domain")),
            list(MakerspaceArchiveRequest.objects.order_by("pk").values("pk", "status")),
            list(SubdomainRequest.objects.order_by("pk").values("pk", "status")),
            list(AuditLog.objects.exclude(action="rls.capability_used").values_list("pk", flat=True)))


def test_every_archive_and_subdomain_action_redirects_anonymous_and_answers_member_and_space_manager_403_with_no_change():
    space, archive = _pending("gm3y-roles")
    _, sub = _label("gm3y-roles-sub", "gm3yroles")
    rows = {SPACE_LIST: space, ARCHIVE_LIST: archive, SUBDOMAIN_LIST: sub}
    member = make_member("gm3y-roles-member", make_space("gm3y-roles-other"))
    manager = make_member("gm3y-roles-manager", space)
    before = _snapshot()
    for who in ("anonymous", "member", "manager"):
        for action, url_name, extra in ACTIONS:
            client = Client(HTTP_HOST="localhost")
            if who != "anonymous":
                client.force_login({"member": member, "manager": manager}[who])
            data = {"action": action, ACTION_CHECKBOX_NAME: [str(rows[url_name].pk)], "index": "0", **extra}
            response = client.post(reverse(url_name), data)
            if who == "anonymous":
                assert response.status_code == 302 and response["Location"].startswith(reverse("admin:login")), (action, response.status_code)
            else:
                assert response.status_code == 403, (who, action, response.status_code)
    assert _snapshot() == before
