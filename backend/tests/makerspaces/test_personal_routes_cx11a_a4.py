"""A4 membership ledgers: retained HTTP writes on both person transports."""
import pytest
from django.apps import apps

from apps.makerspaces.membership_admission_settings import update_settings
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, response_pair, send
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.consent"])
def test_consent_give_read_withdraw_retains_period_and_refuses_replay_off(native, key):
    space, _, foreign, rows = world(native)
    member = rows["membership"]
    client = member_client(member.user, native)
    update_settings(rows["role"].member, space, {"consent_purposes": [
        {"key": "photos", "label": "Photos", "description": "Event photos"}], "privacy_notice_version": "a4"})
    name, kwargs, body = "member-membership-consents", {"makerspace_id": space.pk}, {"purpose": "photos"}
    exact(send(client, name, kwargs, body))
    consent = apps.get_model("makerspaces", "MembershipConsent").objects.get(membership=member)
    assert (consent.purpose, consent.notice_version, consent.withdrawn_at) == ("photos", "a4", None)
    assert audit(space, "membership.consent_given", member).meta["consent_id"] == consent.pk
    assert [r["id"] for r in exact(send(client, name, kwargs, method="get"))["consents"]] == [consent.pk]
    # Retain an actual withdrawn period too, then open another standing period.
    exact(send(client, name, kwargs, body, "delete"))
    consent.refresh_from_db()
    assert consent.withdrawn_at is not None
    assert audit(space, "membership.consent_withdrawn", member).meta["consent_id"] == consent.pk
    exact(send(client, name, kwargs, body))
    current = type(consent).objects.get(membership=member, withdrawn_at__isnull=True)
    assert current.pk != consent.pk
    def outsiders():
        # 481/494/524: own-membership lookup conceals absent standing on BOTH person transports.
        other = member_client(foreign.handler._force_user, False) if not native else foreign
        for method in ("get", "post", "delete"):
            with no_domain_writes():
                exact(send(other, name, kwargs, body, method), 404 if not native else 403,
                      "not_found" if not native else "permission_denied")
    def restored():
        data = exact(send(client, name, kwargs, method="get"))
        assert [r["id"] for r in data["consents"]] == [current.pk, consent.pk]
        exact(send(client, name, kwargs, body))
        assert type(consent).objects.filter(membership=member).count() == 2
        exact(send(client, name, kwargs, body, "delete"))
        current.refresh_from_db()
        assert current.withdrawn_at is not None
    off_restore(space, key, [lambda fresh, m=m: send(client, name, kwargs, body, m)
        for m in ("get", "post", "delete")],
        off=(404, "module_disabled" if key == "membership" else "feature_disabled"),
        outsider=outsiders, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.erasure"])
def test_erasure_request_list_withdraw_retains_request_and_refuses_off(native, key):
    space, _, foreign, rows = world(native)
    client = member_client(rows["membership"].user, native)
    from tests.events.checkin_helpers import make_member
    peer = member_client(make_member(space, username="a4-erasure-peer"), native)
    # The shared world has an existing open request. Exercise its real withdrawal
    # before creating and retaining a second request through HTTP.
    erasure = rows["erasure"]
    kwargs = {"makerspace_id": space.pk, "request_id": erasure.pk}
    exact(send(client, "member-erasure-request-withdraw", kwargs))
    erasure.refresh_from_db()
    assert erasure.status == "withdrawn"
    audit(space, "membership.erasure_withdrawn", erasure)
    listing = {"makerspace_id": space.pk}
    result = exact(send(client, "member-erasure-requests", listing, {"note": "A4 request"}), 201)
    pending = type(erasure).objects.get(pk=result["id"])
    assert (pending.membership_id, pending.status, pending.member_note) == (rows["membership"].pk, "requested", "A4 request")
    audit(space, "membership.erasure_requested", pending)
    withdraw = {**kwargs, "request_id": pending.pk}
    def outsiders():
        # 481/494/524: foreign staff device retains selection refusal; browser is concealed.
        for name, args, method in [("member-erasure-requests", listing, "get"),
            ("member-erasure-requests", listing, "post"), ("member-erasure-request-withdraw", withdraw, "post")]:
            with no_domain_writes():
                exact(send(foreign, name, args, method=method), 403 if native else 404,
                      "permission_denied" if native else "not_found")
        # 520: somebody else's request is not found. Switched off, a peer hears what the owner hears, before any lookup.
        own = response_pair(send(client, "member-erasure-requests", listing, method="get"))
        with no_domain_writes():
            exact(send(peer, "member-erasure-request-withdraw", withdraw), *((404, "not_found") if own[0] == 200 else own))
    def restored():
        data = exact(send(client, "member-erasure-requests", listing, method="get"))
        assert [(r["id"], r["status"]) for r in data] == [(pending.pk, "requested"), (erasure.pk, "withdrawn")]
        exact(send(client, "member-erasure-request-withdraw", withdraw))
        pending.refresh_from_db()
        assert pending.status == "withdrawn"
        audit(space, "membership.erasure_withdrawn", pending)
        exact(send(client, "member-erasure-requests", listing, {"note": "Restored"}), 201)
    off_restore(space, key, [
        lambda fresh: send(client, "member-erasure-requests", listing, method="get"),
        lambda fresh: send(client, "member-erasure-requests", listing, {"note": "A4 request"}),
        lambda fresh: send(client, "member-erasure-request-withdraw", withdraw)],
        off=(404, "module_disabled" if key == "membership" else "feature_disabled"),
        outsider=outsiders, restored=restored)
