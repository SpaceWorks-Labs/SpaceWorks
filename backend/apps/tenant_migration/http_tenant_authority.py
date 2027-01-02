"""Read-only action checks for legacy handlers before a lock can be disclosed."""

from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts import rbac
from apps.admin_api.permissions import require_action
from apps.makerspaces.guards import require_feature, require_module

from .http_tenant_authority_types import WriteAuthority


def _inventory_edit(view, makerspace_id):
    require_module(makerspace_id, "public_inventory")
    require_action(view.request.user, rbac.Action.VIEW_INVENTORY, makerspace_id)
    require_action(view.request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)


def _asset_edit(view, makerspace_id):
    require_module(makerspace_id, "public_inventory")
    require_module(makerspace_id, "asset_units")
    require_action(view.request.user, rbac.Action.VIEW_INVENTORY, makerspace_id)
    require_action(view.request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)


def _asset_retire(view, makerspace_id):
    require_module(makerspace_id, "public_inventory")
    require_module(makerspace_id, "asset_units")
    require_action(view.request.user, rbac.Action.EDIT_INVENTORY, makerspace_id)


def _category_edit(view, _makerspace_id):
    view.get_object()


def _machine_publicity(view, _makerspace_id):
    view._resolve(view.request.user, view.kwargs["pk"])


def _machine_image(view, _makerspace_id):
    view._machine(view.request, view.kwargs["pk"])


def _machine_write(view, _makerspace_id):
    from apps.admin_api.views_machines_actions import _resolved_machine
    from apps.machines import access

    request = view.request
    machine = _resolved_machine(request.user, view.kwargs["pk"])
    route = request.resolver_match.url_name
    if route == "admin-machine-retire":
        allowed = access.can_retire_machine(request.user, machine)
    elif route == "admin-machine-unretire":
        allowed = access.can_unretire_machine(request.user, machine)
    elif route in {"admin-machine-set-status", "admin-machine-usage", "admin-machine-error-logs"}:
        allowed = access.can_operate_machine(request.user, machine)
    else:
        allowed = access.can_manage_machine(request.user, machine)
    if not allowed:
        raise PermissionDenied()


def _machine_downtime(view, _makerspace_id):
    from apps.admin_api.views_machine_downtime import _machine

    _machine(view.request, view.kwargs["pk"], manage=True)


def _machine_document(view, _makerspace_id):
    from apps.admin_api.views_machine_documents import _resolved_document
    from apps.machines import access

    actor = view.request.user
    document = _resolved_document(actor, view.kwargs["pk"])
    if not access.can_manage_machine(actor, document.machine):
        raise PermissionDenied()


def _inventory_image(view, _makerspace_id):
    view._product(view.request, view.kwargs["pk"])


def _makerspace_image(view, makerspace_id):
    view._makerspace(view.request, makerspace_id)


def _website_origins(view, makerspace_id):
    view.space(view.request, makerspace_id)


def _event_image(view, _makerspace_id):
    from apps.events.event_authority import get_event
    from apps.events.event_permissions import EDIT_DETAILS

    get_event(view.request.user, view.kwargs["pk"], EDIT_DETAILS,
              series=view.request.resolver_match.url_name == "admin-event-series-image")


def _shop_image(view, _makerspace_id):
    from apps.shop.gates import MANAGE
    from apps.shop.views_staff_catalogue import product_for

    product_for(view.request, view.kwargs["pk"], MANAGE)


def _booking_image(view, _makerspace_id):
    from apps.bookings.booking_authority import get_space

    get_space(view.request.user, view.kwargs["pk"], "edit_details")


_REVIEW_ACTIONS = {
    "request-accept": rbac.Action.ACCEPT_REQUEST,
    "request-reject": rbac.Action.REJECT_REQUEST,
}
_HANDOVER_ACTIONS = {
    "request-assign-box": rbac.Action.ASSIGN_BOX,
    "request-issue": rbac.Action.ISSUE_REQUEST,
    "request-return-due": rbac.Action.ACCEPT_REQUEST,
    "request-return": rbac.Action.RETURN_REQUEST,
    "request-declare-lost": rbac.Action.RETURN_REQUEST,
    "guest-admin-request-return": rbac.Action.RETURN_REQUEST,
}


def _request_review(view, _makerspace_id):
    from apps.hardware_requests.review_views import _scoped_request

    request = view.request
    _scoped_request(request.user, view.kwargs["pk"], _REVIEW_ACTIONS[request.resolver_match.url_name])


def _request_handover(view, _makerspace_id):
    from apps.hardware_requests.handover_views import _scoped_action_request

    request = view.request
    _scoped_action_request(request, view.kwargs["pk"], _HANDOVER_ACTIONS[request.resolver_match.url_name])


def _member_withdraw(view, makerspace_id):
    from apps.hardware_requests.loan_depth_views import _member_space, _own
    from apps.hardware_requests.models import HardwareRequest

    request = view.request
    space = _member_space(request, makerspace_id, gated=False)
    get_object_or_404(_own(request, HardwareRequest.objects.all(), space), pk=view.kwargs["pk"])
    require_module(space, "request_workflow")
    require_feature(space, "loans.enabled")
    require_feature(space, "loans.withdrawals")


def _member_renew(view, makerspace_id):
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.renewal_workflow import require_self_renewal_allowed, scope_member_renewal
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    from apps.makerspaces.servability import servable_queryset

    actor = view.request.user
    pk = view.kwargs["pk"]
    space = get_object_or_404(servable_queryset(), pk=makerspace_id)
    get_object_or_404(HardwareRequest.objects.only("pk"), pk=pk, makerspace=space, requester=actor)
    get_object_or_404(scope_member_renewal(actor, space), pk=pk, makerspace=space)
    require_module(space, "request_workflow")
    require_self_renewal_allowed(space, MakerspaceLoanPolicy.for_makerspace(space))
    require_feature(space, "loans.renewals")


def _staff_loan(view, makerspace_id):
    from apps.hardware_requests.loan_depth_views import _staff_space
    from apps.hardware_requests.models import HardwareRequest

    request = view.request
    space = _staff_space(request, makerspace_id)
    rows = rbac.scope_by_action(request.user, rbac.Action.ACCEPT_REQUEST, HardwareRequest.objects.all())
    get_object_or_404(rows, makerspace=space, pk=view.kwargs["pk"])
    if request.resolver_match.url_name == "staff-loan-renew":
        require_feature(space, "loans.renewals")


_THREE_IMAGE_METHODS = ("POST", "PUT", "DELETE")
_INVENTORY_EDIT = (rbac.Action.VIEW_INVENTORY, rbac.Action.EDIT_INVENTORY)
_MACHINE_MANAGE = "machines.access.can_manage_machine"
_MACHINE_OPERATE = "machines.access.can_operate_machine"
_BOOKING_EDIT = WriteAuthority("bookings.booking_authority.edit_details", _booking_image)

WRITE_AUTHORITIES = {
    ("admin-inventory-asset-detail", "PATCH"): WriteAuthority(_INVENTORY_EDIT, _asset_edit),
    ("admin-inventory-asset-fix-status", "POST"): WriteAuthority(_INVENTORY_EDIT, _asset_edit),
    ("admin-inventory-asset-retire", "POST"): WriteAuthority(rbac.Action.EDIT_INVENTORY, _asset_retire),
    ("admin-inventory-adjust-quantity", "POST"): WriteAuthority(_INVENTORY_EDIT, _inventory_edit),
    ("admin-inventory-convert-tracking", "POST"): WriteAuthority(_INVENTORY_EDIT, _inventory_edit),
    ("admin-needs-fix-action", "POST"): WriteAuthority(_INVENTORY_EDIT, _inventory_edit),
    ("admin-category-detail", "PATCH"): WriteAuthority(rbac.Action.EDIT_INVENTORY, _category_edit),
    ("admin-category-detail", "DELETE"): WriteAuthority(rbac.Action.EDIT_INVENTORY, _category_edit),
    ("admin-machine-publicity", "PATCH"): WriteAuthority(rbac.Action.MANAGE_MACHINES, _machine_publicity),
    ("admin-machine-detail", "PATCH"): WriteAuthority(_MACHINE_MANAGE, _machine_write),
    ("admin-machine-downtime", "PATCH"): WriteAuthority(_MACHINE_MANAGE, _machine_downtime),
    ("admin-machine-document-detail", "DELETE"): WriteAuthority(_MACHINE_MANAGE, _machine_document),
    ("admin-machine-retire", "POST"): WriteAuthority("machines.access.can_retire_machine", _machine_write),
    ("admin-machine-unretire", "POST"): WriteAuthority("machines.access.can_unretire_machine", _machine_write),
    **{(name, "POST"): WriteAuthority(_MACHINE_OPERATE, _machine_write)
       for name in ("admin-machine-set-status", "admin-machine-usage", "admin-machine-error-logs")},
    **{(name, "POST"): WriteAuthority(_MACHINE_MANAGE, _machine_write)
       for name in ("admin-machine-document-presign", "admin-machine-documents")},
    **{("admin-machine-image", method): WriteAuthority(_MACHINE_MANAGE, _machine_image)
       for method in _THREE_IMAGE_METHODS},
    **{("admin-inventory-image", method): WriteAuthority(_INVENTORY_EDIT, _inventory_image)
       for method in _THREE_IMAGE_METHODS},
    **{(name, method): WriteAuthority(rbac.Action.MANAGE_MAKERSPACE, _makerspace_image)
       for name in ("admin-makerspace-logo", "admin-makerspace-cover") for method in _THREE_IMAGE_METHODS},
    ("website-origins", "PUT"): WriteAuthority(rbac.Action.MANAGE_MAKERSPACE, _website_origins),
    **{(name, method): WriteAuthority("events.event_permissions.EDIT_DETAILS", _event_image)
       for name in ("admin-event-image", "admin-event-series-image") for method in _THREE_IMAGE_METHODS},
    **{("admin-shop-product-image", method): WriteAuthority(rbac.Action.MANAGE_SHOP, _shop_image)
       for method in _THREE_IMAGE_METHODS},
    ("admin-bookable-space-image-presign", "POST"): _BOOKING_EDIT,
    ("admin-bookable-space-image-finalize", "POST"): _BOOKING_EDIT,
    ("admin-bookable-space-image-delete", "DELETE"): _BOOKING_EDIT,
    ("admin-bookable-space-photos", "POST"): _BOOKING_EDIT,
    ("admin-bookable-space-photo-presign", "POST"): _BOOKING_EDIT,
    ("admin-bookable-space-photo-order", "PUT"): _BOOKING_EDIT,
    ("admin-bookable-space-photo", "PATCH"): _BOOKING_EDIT,
    ("admin-bookable-space-photo", "DELETE"): _BOOKING_EDIT,
    **{(f"hardware_requests:{name}", "POST"): WriteAuthority(action, _request_review)
       for name, action in _REVIEW_ACTIONS.items()},
    **{(f"hardware_requests:{name}", "POST"): WriteAuthority(action, _request_handover)
       for name, action in _HANDOVER_ACTIONS.items()},
    ("hardware_requests:member-request-withdraw", "POST"): WriteAuthority("rbac.scope_by_borrower", _member_withdraw),
    ("hardware_requests:member-loan-renew", "POST"): WriteAuthority("scope_member_renewal", _member_renew),
    ("hardware_requests:staff-request-cancel", "POST"): WriteAuthority(rbac.Action.ACCEPT_REQUEST, _staff_loan),
    ("hardware_requests:staff-loan-renew", "POST"): WriteAuthority(rbac.Action.ACCEPT_REQUEST, _staff_loan),
}

ACTION_CHECKS = {pair: declaration.check for pair, declaration in WRITE_AUTHORITIES.items()}


def check_action_authority(declaration, view, targets):
    if len(targets) != 1:
        raise NotFound()
    makerspace_id, = targets
    if declaration.check is not None:
        declaration.check(view, makerspace_id)
        return

    from apps.makerspaces.models import MakerspaceMembership

    actor = view.request.user
    if not MakerspaceMembership._base_manager.filter(
        makerspace_id=makerspace_id, user_id=actor.pk, status="active",
    ).exists():
        raise NotFound()
