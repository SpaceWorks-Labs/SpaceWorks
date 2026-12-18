"""Decision 980 (COMP-4): lost and found, found -> claimed or disposed, claim requests and refusals."""
import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models_lost_found import LostFoundItem
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def staff(name, space, pk=None):
    kwargs = {"makerspace_id": space.pk, **({"pk": pk} if pk else {})}
    return reverse(name, kwargs=kwargs)


def member_list(space):
    return reverse("member-lost-found", kwargs={"makerspace_id": space.pk})


def member_claim(space, pk):
    return reverse("member-lost-found-claim", kwargs={"makerspace_id": space.pk, "pk": pk})


@pytest.fixture
def world():
    space = live_space("lf-space", MODULE_KEYS)
    admin = make_staff(space, username="lf-admin")
    member = make_member(space, username="lf-member")
    return space, admin, authenticated_client(admin), member, authenticated_client(member)


def log(client, space, **body):
    return client.post(staff("admin-lost-found", space), {"description": "Blue hoodie", **body}, format="json")


def test_log_edit_claim_flow_is_audited(world):
    space, admin, client, member, member_client = world
    created = log(client, space, found_location="Workshop bench")
    assert created.status_code == 201, created.content
    pk = created.data["id"]
    assert created.data["status"] == "found" and created.data["found_on"]
    assert client.patch(staff("admin-lost-found-item", space, pk), {"details": "Size L"}, format="json").status_code == 200
    asked = member_client.post(member_claim(space, pk), {"note": "Mine, has my name inside"}, format="json")
    assert asked.status_code == 200 and asked.data["my_claim_pending"] is True
    assert LostFoundItem.objects.get(pk=pk).status == "found"  # a claim request changes no status
    handed = client.post(staff("admin-lost-found-claim", space, pk), {}, format="json")
    assert handed.status_code == 200 and handed.data["status"] == "claimed"
    assert handed.data["claimed_by"] == member.pk  # defaults to the member who asked
    assert member_client.get(member_list(space)).data["results"] == []  # no longer waiting
    actions = set(AuditLog.objects.filter(makerspace=space, action__startswith="lost_found.")
                  .values_list("action", flat=True))
    assert actions == {"lost_found.logged", "lost_found.updated", "lost_found.claim_requested", "lost_found.claimed"}


def test_hand_over_to_a_visitor_by_name_and_dispose(world):
    space, _, client, _, _ = world
    first = log(client, space).data["id"]
    second = log(client, space, description="Odd glove").data["id"]
    assert client.post(staff("admin-lost-found-claim", space, first), {}, format="json").status_code == 400  # nobody named
    named = client.post(staff("admin-lost-found-claim", space, first), {"claimed_by_name": "A visitor"}, format="json")
    assert named.status_code == 200 and named.data["claimed_by_label"] == "A visitor"
    gone = client.post(staff("admin-lost-found-dispose", space, second), {"note": "Donated after 30 days"}, format="json")
    assert gone.status_code == 200 and gone.data["status"] == "disposed"
    assert AuditLog.objects.filter(makerspace=space, action="lost_found.disposed").count() == 1


def test_status_only_moves_forward(world):
    space, _, client, _, _ = world
    pk = log(client, space).data["id"]
    client.post(staff("admin-lost-found-dispose", space, pk), {}, format="json")
    for name, body in (("admin-lost-found-claim", {"claimed_by_name": "x"}), ("admin-lost-found-dispose", {})):
        assert client.post(staff(name, space, pk), body, format="json").status_code == 400
    assert client.patch(staff("admin-lost-found-item", space, pk), {"details": "x"}, format="json").status_code == 400
    with pytest.raises(IntegrityError), transaction.atomic():  # the database refuses an impossible combination
        LostFoundItem.objects.filter(pk=pk).update(status="claimed")


def test_only_active_members_of_this_space_can_receive_an_item(world):
    space, _, client, _, _ = world
    pk = log(client, space).data["id"]
    outsider = make_member(live_space("lf-elsewhere", MODULE_KEYS), username="lf-outsider")
    refused = client.post(staff("admin-lost-found-claim", space, pk), {"claimed_by": outsider.pk}, format="json")
    assert refused.status_code == 400
    assert LostFoundItem.objects.get(pk=pk).status == "found"


def test_a_second_member_cannot_take_over_an_open_claim_request(world):
    space, _, client, _, member_client = world
    pk = log(client, space).data["id"]
    assert member_client.post(member_claim(space, pk), {}, format="json").status_code == 200
    assert member_client.post(member_claim(space, pk), {}, format="json").status_code == 200  # same person: idempotent
    other = authenticated_client(make_member(space, username="lf-rival"))
    assert other.post(member_claim(space, pk), {}, format="json").status_code == 400
    listing = other.get(member_list(space)).data["results"]
    assert listing[0]["claim_pending"] is True and listing[0]["my_claim_pending"] is False


def test_refusals_403_404_and_switch_off(world):
    space, _, client, _, member_client = world
    pk = log(client, space).data["id"]
    reader = authenticated_client(make_staff(space, username="lf-reader", role_slug="inventory_manager"))
    assert reader.post(staff("admin-lost-found", space), {"description": "x"}, format="json").status_code == 403
    assert reader.post(staff("admin-lost-found-dispose", space, pk), {}, format="json").status_code == 403
    outsider = authenticated_client(make_staff(live_space("lf-other", MODULE_KEYS), username="lf-outsider-staff"))
    assert outsider.get(staff("admin-lost-found", space)).status_code in (403, 404)
    stranger = authenticated_client(make_member(live_space("lf-stranger-space", MODULE_KEYS), username="lf-stranger"))
    assert stranger.get(member_list(space)).status_code == 404
    assert stranger.post(member_claim(space, pk), {}, format="json").status_code == 404
    space.enabled_features = [f for f in space.enabled_features if f != "membership.lost_found"]
    space.save()
    assert client.get(staff("admin-lost-found", space)).status_code == 404
    assert member_client.get(member_list(space)).status_code == 404
    assert LostFoundItem.objects.filter(pk=pk).exists()  # data kept


def test_members_never_see_staff_only_fields_and_staff_sees_history(world):
    space, _, client, _, member_client = world
    pk = log(client, space).data["id"]
    row = member_client.get(member_list(space)).data["results"][0]
    assert set(row) == {"id", "description", "details", "found_on", "found_location", "claim_pending",
                        "my_claim_pending"}
    client.post(staff("admin-lost-found-dispose", space, pk), {}, format="json")
    history = client.get(staff("admin-lost-found", space), {"status": "disposed"})
    assert history.data["count"] == 1 and timezone.now()
