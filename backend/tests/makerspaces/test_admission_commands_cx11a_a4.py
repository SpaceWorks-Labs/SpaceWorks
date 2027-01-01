"""A4 applicant resubmission and photo-presign consumer switches."""
import pytest
from django.apps import apps

from apps.evidence import storage
from apps.makerspaces import member_card_storage
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.ask_changes"])
def test_applicant_resubmission_retains_answer_and_off_ask_policy_does_not_trap_applicant(native, key):
    space, _, _, rows = world(native)
    user = rows["membership"].user
    client = member_client(user, native)
    peer = member_client(make_member(space, username="a4-applicant-peer"), native)
    request = apps.get_model("makerspaces", "MembershipRequest").objects.create(
        makerspace=space, user=user, kind="request", state="changes_requested", admission_managed=True,
        selected_plan=rows["plan"], changes_rounds=1)
    kwargs = {"pk": request.pk}
    body = {"application_answers": {}}
    def effect():
        exact(send(client, "membership-request-resubmit", kwargs, body, "patch"))
        request.refresh_from_db()
        assert (request.state, request.changes_rounds) == ("requested", 1)
        audit(space, "membership.request_resubmitted", request)
    def outsider():
        # 481/494/520: addressed applicant row resolves before every switch.
        with no_domain_writes():
            exact(send(peer, "membership-request-resubmit", kwargs, body, "patch"), 404, "not_found")
    outsider()
    if key == "membership":
        # Retain one successful request, and use a second changes-requested row
        # to prove an actual resubmission after restoration.
        effect()
        def restored():
            type(request).objects.filter(pk=request.pk).update(state="changes_requested")
            exact(send(client, "membership-request-resubmit", kwargs, body, "patch"))
            request.refresh_from_db()
            assert request.state == "requested"
        off_restore(space, key, [lambda fresh: send(client, "membership-request-resubmit", kwargs, body, "patch")],
            off=(404, "module_disabled"), outsider=outsider, restored=restored)
    else:
        # ask_changes governs STAFF asking, not a pending applicant's response.
        # Shipped resubmit contract; no invented refusal on this consumer (500).
        field, original = disable(space, key)
        effect()
        outsider()
        restore(space, field, original)
        request.refresh_from_db()
        assert request.state == "requested"


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.join_photo"])
def test_join_photo_presign_is_staging_only_and_photo_policy_off_refuses_without_write(native, key, monkeypatch):
    space, _, _, rows = world(native)
    type(rows["plan"]).objects.filter(pk=rows["plan"].pk).update(join_photo="optional")
    client = member_client(rows["membership"].user, native)
    calls = []
    from tests.events.ticketing_helpers import account
    outsider = member_client(account("a4-photo-applicant"), native)
    def presign(final_key, content_type, *, max_bytes, **_more):
        assert max_bytes == member_card_storage.photo_max_bytes()
        calls.append((final_key, content_type))
        return {"url": "https://storage.example/" + storage.staging_key(final_key), "method": "PUT"}
    monkeypatch.setattr(storage, "presigned_upload", presign)
    kwargs, body = {"makerspace_id": space.pk}, {"plan_id": rows["plan"].pk, "content_type": "image/png"}
    def enabled():
        # Admission photo is an active-account utility (486/494); a prospective
        # applicant deliberately needs no host-space membership.
        for actor in (client, outsider):
            data = exact(send(actor, "member-admission-photo", kwargs, body), 201)
            assert data["object_key"].startswith(f"member-cards/{space.pk}/")
            assert data["url"].endswith(storage.staging_key(data["object_key"]))
    enabled()
    before = domain_snapshot()
    field, original = disable(space, key)
    count = len(calls)
    with no_domain_writes():
        response = send(client, "member-admission-photo", kwargs, body)
    if key == "membership":
        exact(response, 404, "module_disabled")
    else:
        # This is a policy consumer: the decided field-validation contract is
        # the plan no longer collecting a photo, rather than a fictitious route.
        exact(response, 400, "invalid")
    with no_domain_writes():
        other = send(outsider, "member-admission-photo", kwargs, body)
        exact(other, 404, "module_disabled") if key == "membership" else exact(other, 400, "invalid")
    assert len(calls) == count
    assert domain_snapshot() == before
    restore(space, field, original)
    enabled()
    assert domain_snapshot() == before
