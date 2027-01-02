"""Round 15 lane B shard 05 (decisions 760, 898): the quote-expiry and invitation-expiry comparisons, decided by WHICH refusal the real function raises.

* ``machines.service_workflow_review.decline_quote(expired=True)``  an expired decline cancels the quoted job once ``quote_expires_at <= now`` (inclusive) and is a no-op before
* ``machines.service_workflow_review.approve_quote``  a quote is refused as expired once ``quote_expires_at <= now`` (inclusive); before it the next check (the digest) refuses instead
* ``organizations.services_invitations.redeem_invitation``  an invitation is refused as expired once ``expires_at <= now`` (inclusive); before it the next check (the creator's grant) refuses instead
"""
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r13_11_census_D04 import _job
from tests.census.round11_r5_world_census_D04 import ZERO, liveness
from tests.census.round11_r8_world_census_D04 import effect
from tests.census.scenarios_census_D04 import key

_W = "machines.service_workflow_review"
_QUOTED = {"status": "quoted", "quote_digest": "census-digest"}


def _quoted(tenant, value):
    row = _job("quote_expires_at", **_QUOTED)(tenant, value)
    type(row).objects.filter(pk=row.pk).update(member=tenant.member)
    row.member = tenant.member
    return row


def _decline(invoke, tenant, at, row):
    from apps.machines import service_workflow_review as flow
    with mock.patch.object(flow, "_lock_scope"), mock.patch.object(flow, "_audit_transition"), mock.patch.object(flow, "_notify"):
        invoke(row, None, expired=True)


def _approve(invoke, tenant, at, row):
    from apps.machines import service_workflow_review as flow
    from apps.payments.pricing.errors import PriceChanged
    with mock.patch.object(flow, "member_quote", return_value={}):
        try:
            invoke(row, tenant.member, digest="not-the-digest")
        except flow.ServiceInvalidTransition:
            return [row.pk]  # refused as expired
        except PriceChanged:
            return []  # got past the expiry check to the digest check
    raise AssertionError("approve_quote accepted a wrong digest")


def _invitation(tenant, value):
    from apps.organizations.models import Organization, OrganizationInvitation
    from apps.organizations.services_invitations import _digest
    organization = fill(Organization, {}, slug="org-" + uuid4().hex[:10])
    return fill(OrganizationInvitation, {}, organization=organization, token_digest=_digest("census-invitation-token-" + str(organization.pk)),
                created_by=None, expires_at=value)


def _redeem(invoke, tenant, at, row):
    from apps.organizations import services_invitations as module
    try:
        invoke("census-invitation-token-" + str(row.organization_id), actor=tenant.member)
    except module.InvitationExpired:
        return [row.pk]
    except module.InvitationGrantChanged:
        return []
    raise AssertionError("redeem_invitation accepted an invitation without a creator")


CASES = {
    key(_W, "decline_quote"): liveness(key(_W, "decline_quote"), ((_quoted, "due_lte", ZERO),),
                                       effect(_decline, lambda row: row.status == "cancelled"), scoped=False, per_probe=True),
    key(_W, "approve_quote"): liveness(key(_W, "approve_quote"), ((_quoted, "due_lte", ZERO),), _approve, scoped=False, per_probe=True),
    key("organizations.services_invitations", "redeem_invitation"): liveness(
        key("organizations.services_invitations", "redeem_invitation"), ((_invitation, "due_lte", ZERO),), _redeem, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
