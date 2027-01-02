"""Round 32 lane B shard 06 (decisions 627, 760, 1016): stored-instant liveness rows of the admin and member-activity reads (``round11_r5_world.liveness``).

Each row stores ONE instant, runs the real function at ``end - 1us`` / ``end`` / ``end + 1us`` and asserts the row is in (or out of) the answer by the function's own rule.

* ``admin_api.views_machine_job_board.JobBoardView.get``  ``overdue_pickup_ids`` lists a ready job once ``completed_at <= now - UNCOLLECTED_AFTER_DAYS`` (inclusive; ELAPSED days).
* ``admin_api.views_email_logs.EmailLogListView.get``  ``recent_days`` keeps a log while ``created_at >= now - days`` (inclusive; ELAPSED days).
* ``admin_api.views_machine_access.MachineAccessView.get``  the default ``live`` filter keeps a grant while ``expires_at > now`` (strict).
* ``admin_api.member_activity_membership.membership_profile``  a certification counts while ``expires_at > now`` (strict).
* ``makerspaces.profile_achievements._roles``  a crew role of a public event is listed once ``event.starts_at <= now`` (inclusive).
* ``makerspaces.member_activity_service.member_activity``  ``currently_checked_in`` while the open presence session has ``expires_at > now`` (strict).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r27_04_census_D04 import finished_job
from tests.census.round11_r5_world_census_D04 import ZERO, liveness, make
from tests.census.scenarios_census_D04 import key

DAYS = 7


def api(tenant):
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(tenant.actor)
    return client


def get_ok(tenant, name, params=None):
    from django.urls import reverse
    response = api(tenant).get(reverse(name, kwargs={"makerspace_id": tenant.space.pk}), params or {})
    assert response.status_code == 200, (name, response.status_code, getattr(response, "data", None))
    return response.data


def board_call(invoke, tenant, at, row):
    return get_ok(tenant, "admin-machine-job-board", {"machine_type_id": row.queue.machine_type_id})["overdue_pickup_ids"]


def email_call(invoke, tenant, at, row):
    return [item["id"] for item in get_ok(tenant, "admin-email-logs", {"recent_days": DAYS})["results"]]


def grant(tenant, value):
    from apps.machines.models_access_grants import MachineAccessGrant
    _kind, machine = new_machine(tenant.space, "r32b")
    return fill(MachineAccessGrant, tenant.ctx, makerspace=tenant.space, machine=machine, member=tenant.member, expires_at=value)


def access_call(invoke, tenant, at, row):
    return [item["id"] for item in get_ok(tenant, "admin-machine-access")["results"]]


def certification(tenant, value):
    from apps.machines.models import CertificationGrant, CertificationType
    from apps.makerspaces.models import MakerspaceMembership
    membership = MakerspaceMembership.objects.get(makerspace=tenant.space, user=tenant.member)
    kind, _machine = new_machine(tenant.space, "r32b")
    ctype = fill(CertificationType, tenant.ctx, makerspace=tenant.space, machine_type=kind, name="Cert " + uuid4().hex[:8])
    return fill(CertificationGrant, tenant.ctx, membership=membership, certification_type=ctype, expires_at=value)


def profile_call(invoke, tenant, at, row):
    return invoke(tenant.actor, tenant.space, tenant.member)["certifications"]


def presence(tenant, value):
    from apps.makerspaces.models import MakerspaceMembership
    from apps.presence.models import PresenceSession
    membership = MakerspaceMembership.objects.get(makerspace=tenant.space, user=tenant.member)
    return fill(PresenceSession, tenant.ctx, makerspace=tenant.space, member=tenant.member, account=tenant.member, membership=membership,
                started_at=value - timedelta(hours=1), ended_at=None, expires_at=value)


def activity_call(invoke, tenant, at, row):
    from apps.makerspaces.models import MakerspaceMembership
    membership = MakerspaceMembership.objects.select_related("makerspace", "user").get(makerspace=tenant.space, user=tenant.member)
    return invoke(membership)["currently_checked_in"]


def role_assignment(tenant, value):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from tests.events.checkin_helpers import make_event
    event = make_event(tenant.space, starts_at=value, ends_at=value + timedelta(hours=2))
    return fill(EventRoleAssignment, tenant.ctx, event=event, member=tenant.member, role="volunteer", state="approved")


def roles_call(invoke, tenant, at, row):
    return bool(list(invoke(tenant.member, [tenant.space.pk])))


_J, _E, _A = "admin_api.views_machine_job_board", "admin_api.views_email_logs", "admin_api.views_machine_access"
_board, _email, _access = key(_J, "JobBoardView.get"), key(_E, "EmailLogListView.get"), key(_A, "MachineAccessView.get")
_roles = key("makerspaces.profile_achievements", "_roles")
_profile, _activity = key("admin_api.member_activity_membership", "membership_profile"), key("makerspaces.member_activity_service", "member_activity")
CASES = {
    _board: liveness(_board, ((finished_job, "due_lte", timedelta(days=14)),), board_call),
    _email: liveness(_email, ((make("apps.integrations.models_email.EmailLog", "created_at", status="pending", to_email="r32b@example.test", subject="s"),
                               "live_gte", timedelta(days=DAYS)),), email_call),
    _access: liveness(_access, ((grant, "live_gt", ZERO),), access_call),
    _profile: liveness(_profile, ((certification, "live_gt", ZERO),), profile_call, scoped=False, flag=True),
    _roles: liveness(_roles, ((role_assignment, "due_lte", ZERO),), roles_call, scoped=False, flag=True),
    _activity: liveness(_activity, ((presence, "live_gt", ZERO),), activity_call, scoped=False, flag=True),
}
DATABASE_CASES = set(CASES)
