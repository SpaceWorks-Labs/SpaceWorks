"""Round 15 lane A shard 02 (decisions 760, 898): the hosting-request heavy world (platform rows, no tenant scoping).

A hosting request carries two stored instants and writes one: a link is alive strictly before ``verification_expires_at`` / ``invite_expires_at`` (``expires > now``), and every fresh link is
stamped ``now + 48 h`` (an ELAPSED duration by design, decision 898, so across a DST change the wall time moves but the elapsed time does not). The mail enqueue is a recorder.

* ``workflow.open_by_token``    a pending-verification link is consumed (request becomes SUBMITTED) only while ``verification_expires_at > now``
* ``workflow.submit_invited``   an invitation answer is accepted only while ``invite_expires_at > now``
* ``workflow.create_public``    the emailed link expires exactly 48 elapsed hours after the submission instant
* ``workflow.request_changes``  the fresh status link a reviewer sends expires exactly 48 elapsed hours after the request for changes
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from django.http import Http404

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze, liveness
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import EDGE, key

TTL = timedelta(hours=48)
_DATA = {"space_name": "Census space", "applicant_email": "applicant@example.test", "applicant_name": "Applicant"}


def _request(tenant, **values):
    from apps.hosting_requests import tokens
    from apps.hosting_requests.models import HostingRequest
    raw = "census-" + uuid4().hex
    row = fill(HostingRequest, tenant.ctx, space_name="Census space", access_token_digest=tokens.digest(raw), **values)
    row.raw = raw
    return row


def _pending(tenant, value):
    from apps.hosting_requests.models import HostingRequest as H
    return _request(tenant, status=H.Status.PENDING_VERIFICATION, source=H.Source.PUBLIC, inviter_kind="", verification_expires_at=value)


def _invited(tenant, value):
    from apps.hosting_requests import tokens
    from apps.hosting_requests.models import HostingRequest as H
    raw = "census-" + uuid4().hex
    row = fill(H, tenant.ctx, space_name="Census space", status=H.Status.INVITED, source=H.Source.INVITED, inviter_kind=H.InviterKind.MAKERSPACE,
               inviter_makerspace=tenant.space, invite_token_digest=tokens.digest(raw), invite_expires_at=value)
    row.raw = raw
    return row


def _answered(by_data):
    def call(invoke, tenant, at, row):
        from apps.hosting_requests.models import HostingRequest as H
        with mock.patch("apps.hosting_requests.notifications.schedule_new"), mock.patch("apps.hosting_requests.notifications.schedule_verify"):
            try:
                invoke(row.raw, dict(_DATA)) if by_data else invoke(row.raw)
            except Http404:
                return set()
        moved = H.objects.get(pk=row.pk).status
        return {row.pk} if moved != (H.Status.INVITED if by_data else H.Status.PENDING_VERIFICATION) else set()
    return call


def create_public(invoke, case, patch):
    from apps.hosting_requests.models import HostingRequest
    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        with mock.patch("apps.hosting_requests.notifications.schedule_verify"):
            row, raw = invoke(dict(_DATA))
        assert HostingRequest.objects.get(pk=row.pk).verification_expires_at == at + TTL, (case.name, at)


def request_changes(invoke, case, patch):
    from apps.hosting_requests.models import HostingRequest as H
    end = case.bounds[1]
    actor = new_user("r15a")
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        row = fill(H, {}, space_name="Census space", status=H.Status.SUBMITTED, source=H.Source.PUBLIC, inviter_kind="")
        with mock.patch("apps.hosting_requests.applicant.admin_available", return_value=True), \
                mock.patch("apps.hosting_requests.applicant.is_superadmin", return_value=True), \
                mock.patch("apps.hosting_requests.notifications.schedule_changes_requested"):
            invoke(actor, row.pk, "Please add the missing details.")
        fresh = H.objects.get(pk=row.pk)
        assert fresh.status == H.Status.CHANGES_REQUESTED and fresh.verification_expires_at == at + TTL, (case.name, at)


_W = "hosting_requests.workflow"
CASES = {
    key(_W, "open_by_token"): liveness(key(_W, "open_by_token"), ((_pending, "live_gt", ZERO),), _answered(False), scoped=False, per_probe=True),
    key(_W, "submit_invited"): liveness(key(_W, "submit_invited"), ((_invited, "live_gt", ZERO),), _answered(True), scoped=False, per_probe=True),
    key(_W, "create_public"): callable_case(key(_W, "create_public"), create_public),
    key(_W, "request_changes"): callable_case(key(_W, "request_changes"), request_changes),
}
DATABASE_CASES = set(CASES)
