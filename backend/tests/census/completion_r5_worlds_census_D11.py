"""Service-built subjects and refusal arrangements for the round-5 commands.

No status, quantity or permission is written with a raw UPDATE: every starting
state is produced by the same workflow services the HTTP route calls, so the
reservation arithmetic and audit trail are the product's own. Setup commits
before any HTTP dispatch (decision 613).
"""
import re
from types import SimpleNamespace
from uuid import uuid4

from django.core.cache import cache
from django.db import connection
from django.urls import resolve

PARAMETER = re.compile(r"<(?:\w+:)?(\w+)>")


def mounted_url(operation, **bindings):
    def substitute(match):
        return str(bindings[match.group(1)])

    path = PARAMETER.sub(substitute, operation.path)
    match = resolve(path)
    assert (match.view_name, match.func) == (operation.name, operation.callback), (operation.key, path)
    return path


def serializer_for(owner):
    from apps.hardware_requests import loan_depth_views, serializers_handover
    from apps.operations import serializers_problem_reports as problems
    return {"AcceptRequestView": serializers_handover.AcceptRequestSerializer,
            "RejectRequestView": serializers_handover.RejectRequestSerializer,
            "AssignBoxView": serializers_handover.AssignBoxSerializer,
            "StaffRequestCancelView": loan_depth_views.CancelRequestSerializer,
            "ProblemReportTriageView": problems.ProblemReportTriageSerializer}.get(owner)


def pending_request(world, token, *, quantity=3):
    """A real submitted request for a fresh member and a fresh product (10 units)."""
    from apps.hardware_requests import workflow
    from apps.hardware_requests.request_workflow import RequesterSnapshot
    from tests.return_helpers import make_product, make_user

    member = make_user("d11r5-m-" + token, access_status="active")
    product = make_product(world.space, name="D11 r5 " + token, total_quantity=10, available_quantity=10)
    snapshot = RequesterSnapshot(username=member.username, name="", email="", phone="")
    request = workflow.submit_request(world.space, [{"product": product, "quantity": quantity}], "",
                                      requester_principal=member, contact_snapshot=snapshot, audit_actor=member)
    return member, product, request


def problem_report(world, member, token):
    from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, PublicToolLoan

    request = HardwareRequest.objects.create(makerspace=world.space, requester=member,
                                             requester_username=member.username, status="returned")
    loan = PublicToolLoan.objects.create(makerspace=world.space, request=request, requester=member,
        target_type="direct", target_id=request.pk, target_label="D11 r5 drill " + token, source="admin_direct")
    return PublicProblemReport.objects.create(makerspace=world.space, request=request, requester=member,
                                              loan=loan, note="D11 r5 loose handle " + token)


def build(operation, command, world, transport):
    """The world plus the exact request body and URL for one mounted command."""
    from apps.hardware_requests import workflow

    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 r5 construction needs committed setup (613)"
    owner = command.owner.rsplit(".", 1)[-1]
    token = uuid4().hex[:10]
    objects = world.objects
    member, product, request = pending_request(world, token)
    objects.update(member=member, product_r5=product, request=request, item=request.items.get())
    bindings, body = {"makerspace_id": world.space.pk}, {}
    if owner in {"AcceptRequestView", "RejectRequestView"}:
        body = ({"accepted_quantities": [{"item_id": objects["item"].pk, "quantity": 2}]}
                if owner == "AcceptRequestView" else {"reason": "D11 unavailable " + token})
    elif owner in {"AssignBoxView", "StaffRequestCancelView"}:
        accepted = {objects["item"].pk: 3 if owner == "AssignBoxView" else 2}
        objects["request"] = workflow.accept_request(world.actor, request, accepted=accepted)
        body = ({"box_code": objects["box"].code} if owner == "AssignBoxView"
                else {"reason": "D11 duplicate " + token})
    elif owner.startswith("ProblemReport"):
        objects["report"] = problem_report(world, member, token)
        body = {"outcome": "no_issue", "note": "D11 inspected " + token} if owner.endswith("TriageView") else {}
    else:
        raise AssertionError((command, "Missing round-5 world"))
    # A same-space bystander proves a command touches only its own subject.
    other_member, other_product, other = pending_request(world, "b" + token)
    objects.update(bystander=other, bystander_item=other.items.get(), bystander_product=other_product)
    target = objects["report" if owner.startswith("ProblemReport") else "request"]
    if "<int:pk>" in operation.path:
        bindings["pk"] = target.pk
    url = mounted_url(operation, **bindings)
    checker = serializer_for(owner)
    if checker is not None:
        checked = checker(data=body)
        assert checked.is_valid(), checked.errors
    return SimpleNamespace(world=world, command=command, operation=operation, transport=transport,
                           url=url, body=body, client=world.clients[transport], target=target, owner=owner)


def send(case, *, client=None, url=None, body=None):
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    cache.clear()
    return getattr(client or case.client, case.command.method.lower())(
        url or case.url, case.body if body is None else body, format="json")


def staff_client(world, transport, *, role_slug, space=None, action=None):
    """A real, MFA-stamped staff actor holding `role_slug`, with both live clients."""
    from apps.accounts import mfa_policy, rbac
    from apps.accounts.staff_identity import has_staff_role
    from tests.accounts.account_factories import make_staff
    from tests.accounts.mfa_helpers import enrolled
    from tests.census.completion_worlds_census_D11 import warm_browser
    from tests.census.inventory_census_D07 import clients_for

    home = space or world.space
    actor = make_staff(home, username="d11r5-" + role_slug + "-" + uuid4().hex[:10], role_slug=role_slug)
    factor, _ = enrolled(actor)
    mfa_policy.stamp(actor, factor)
    assert has_staff_role(actor, home.pk) is True
    if action is not None:
        assert rbac.can(actor, action, home.pk) is False
    clients = clients_for(actor, home)
    if transport == "browser":
        warm_browser(clients["browser"], actor)
    return clients[transport]


def foreign_client(world, transport):
    """Staff of a different makerspace: no standing in the case's space."""
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    other = live_space("d11r5-foreign-" + uuid4().hex[:10], MODULE_KEYS)
    return staff_client(world, transport, role_slug="space_manager", space=other)


def arrange(case, kind):
    """Mutate a fresh case into one refusal; return (status, code, client_or_None)."""
    from apps.accounts import rbac
    from apps.hardware_requests import workflow
    from apps.hardware_requests.problem_report_workflow import triage_problem_report

    owner, world, objects = case.owner, case.world, case.world.objects
    if kind == "state":
        if owner == "AcceptRequestView":
            workflow.accept_request(world.actor, objects["request"])
        elif owner == "RejectRequestView":
            workflow.reject_request(world.actor, objects["request"], "D11 first")
        elif owner == "StaffRequestCancelView":
            workflow.cancel_request(world.actor, objects["request"], by_owner=False, reason="first")
        elif owner == "AssignBoxView":
            # A pending (never accepted) request cannot be given a box.
            case.url = mounted_url(case.operation, pk=objects["bystander"].pk)
        elif owner == "ProblemReportTriageView":
            triage_problem_report(objects["report"], world.actor, outcome="no_issue", resolutions=[], note="first")
        else:
            raise AssertionError((owner, "Missing state refusal"))
        return 409, "invalid_transition", None
    if kind == "action":
        action = {"AcceptRequestView": rbac.Action.ACCEPT_REQUEST, "RejectRequestView": rbac.Action.REJECT_REQUEST,
                  "AssignBoxView": rbac.Action.ASSIGN_BOX, "StaffRequestCancelView": rbac.Action.ACCEPT_REQUEST,
                  "ProblemReportResolveView": rbac.Action.EDIT_INVENTORY,
                  "ProblemReportTriageView": rbac.Action.EDIT_INVENTORY}[owner]
        return 403, "permission_denied", staff_client(world, case.transport, role_slug="machine_manager", action=action)
    if kind == "tenant":
        # 481/494: the browser answers the missing-space 404; a native grant fixed to
        # another space keeps authentication's 403 (decisions 494/524).
        pair = (403, "permission_denied") if case.transport == "native" else (404, "not_found")
        return (*pair, foreign_client(world, case.transport))
    if kind == "absent":
        from apps.hardware_requests.models import PublicProblemReport
        pk = objects["report"].pk + 10_000_000
        assert not PublicProblemReport.objects.filter(pk=pk).exists()
        case.url = mounted_url(case.operation, makerspace_id=world.space.pk, pk=pk)
        return 404, "not_found", None
    raise AssertionError((kind, "Unknown refusal kind"))
