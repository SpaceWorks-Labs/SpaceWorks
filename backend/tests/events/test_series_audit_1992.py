from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from apps.events import services_series_collaboration, services_series_images, services_series_templates
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.events.test_event_series_collaboration import make_manager, make_series, make_space


def test_series_capacity_counts_participant_occupancy_and_order_holds():
    from apps.events import capacity
    from apps.events.exceptions import CapacityConflict

    event = SimpleNamespace(confirmed_count=2)
    with patch.object(capacity, "held_seats", return_value=1):
        services_series_templates._require_room(event, 3)
        with pytest.raises(CapacityConflict) as error:
            services_series_templates._require_room(event, 2)
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 409
    assert response.data["code"] == "capacity_conflict"


@pytest.mark.django_db
@pytest.mark.parametrize("operation", ["invite", "remove", "respond", "remove_image"])
def test_direct_series_mutations_require_the_same_authority_as_the_views(operation):
    host, partner, unrelated = (make_space(name) for name in ("audit-host", "audit-partner", "audit-unrelated"))
    manager = make_manager(host, "audit-host-manager")
    outsider = make_manager(unrelated, "audit-unrelated-manager")
    series, _ = make_series(host, manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=manager, slugs=[partner.slug],
    ).get()
    operations = {
        "invite": lambda: services_series_collaboration.invite_collaborators(series, actor=outsider, slugs=[]),
        "remove": lambda: services_series_collaboration.remove_collaborator(invitation.pk, actor=outsider),
        "respond": lambda: services_series_collaboration.respond(invitation, actor=outsider, accept=True),
        "remove_image": lambda: services_series_images.remove_image(series, outsider),
    }
    with pytest.raises(Http404) as error:
        operations[operation]()
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 404
    assert response.data["code"] == "not_found"
    invitation.refresh_from_db()
    assert invitation.status == invitation.Status.INVITED


@pytest.mark.django_db
def test_series_invitation_refuses_a_partner_manager_whose_account_now_requires_password_rotation():
    host, partner = make_space("audit-active-host"), make_space("audit-active-partner")
    manager = make_manager(host, "audit-active-host-manager")
    partner_manager = make_manager(partner, "audit-active-partner-manager")
    series, _ = make_series(host, manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=manager, slugs=[partner.slug],
    ).get()
    type(partner_manager).objects.filter(pk=partner_manager.pk).update(must_change_password=True)
    with pytest.raises(PermissionDenied) as error:
        services_series_collaboration.respond(invitation, actor=partner_manager, accept=True)
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 403
    assert response.data["code"] == "permission_denied"
    invitation.refresh_from_db()
    assert invitation.status == invitation.Status.INVITED
