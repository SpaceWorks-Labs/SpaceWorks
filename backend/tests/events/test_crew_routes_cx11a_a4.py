"""A4 crew commands preserve free places, roster labels, order and public opt-in."""
import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.checkin_helpers import make_event, make_member
from tests.events.route_support_cx11a_a4 import audit, event_outsider, exact, off_restore, send
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
A, M = "events-programme-admin-", "events-programme-member-"


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.crew"])
def test_crew_signup_decide_edit_reorder_remove_withdraw_retains_rows_and_free_place(native, key):
    space, staff, foreign, rows = world(native)
    # Crew admission uses an ordinary event; hackathon admission requires its own mapping.
    event = make_event(space)
    policy = apps.get_model("events", "EventParticipationSettings").for_event(event)
    policy.crew_signup_open, policy.crew_approval_required = True, True
    policy.save()
    user, second = [make_member(space, username=n) for n in ("a4-crew-one", "a4-crew-two")]
    client, second_client = member_client(user, native), member_client(second, native)
    args = {"pk": event.pk}
    signup = {"crew_role": "Desk helper", "dietary": "vegan", "show_publicly": True}
    first = exact(send(client, M + "crew-signup", args, signup), 201)["crew"]
    crew = apps.get_model("events", "EventCrewMember").objects.get(pk=first["id"])
    assert (crew.state, crew.member_id, crew.registration_id) == ("applied", user.pk, None)
    audit(space, "event.crew.signed_up", crew)
    crew_args = {**args, "crew_id": crew.pk}
    decision = {"approve": True, "expected_version": crew.version}
    exact(send(staff, A + "crew-decide", crew_args, decision))
    crew.refresh_from_db()
    assert (crew.state, crew.registration.is_crew, crew.registration.status) == ("approved", True, "registered")
    audit(space, "event.crew.approved", crew)
    registration_id = crew.registration_id
    before_replay = domain_snapshot()
    with no_domain_writes():
        repeated = exact(send(staff, A + "crew-decide", crew_args, decision), 409, "stale_version")
        assert repeated["current_version"] == crew.version
        exact(send(staff, A + "crew-decide", crew_args,
            {"approve": True, "expected_version": crew.version}), 409, "invalid_transition")
    assert domain_snapshot() == before_replay
    edit = {"expected_version": crew.version, "crew_role": "Front desk", "staff_hidden": False}
    exact(send(staff, A + "crew-detail", crew_args, edit, "patch"))
    crew.refresh_from_db()
    assert crew.crew_role == "Front desk"
    audit(space, "event.crew.updated", crew)
    reorder = {"ids": [crew.pk]}
    ordered = exact(send(staff, A + "crew-reorder", args, reorder))
    assert [(r["id"], r["position"]) for r in ordered] == [(crew.pk, 1)]
    audit(space, "event.crew.reordered", event)
    second_data = exact(send(second_client, M + "crew-signup", args, signup), 201)["crew"]
    withdrawn_crew = type(crew).objects.get(pk=second_data["id"])
    exact(send(second_client, M + "crew-withdraw", args))
    withdrawn_crew.refresh_from_db()
    assert withdrawn_crew.state == "withdrawn"
    audit(space, "event.crew.withdrawn", withdrawn_crew)
    exact(send(staff, A + "crew-remove", crew_args))
    crew.refresh_from_db()
    crew.registration.refresh_from_db()
    assert (crew.state, crew.registration.status) == ("removed", "cancelled")
    audit(space, "event.crew.removed", crew)
    calls = [(staff, A + "crew-decide", crew_args, decision, "post"),
             (staff, A + "crew-detail", crew_args, edit, "patch"),
             (staff, A + "crew-reorder", args, reorder, "post"),
             (staff, A + "crew-remove", crew_args, {}, "post"),
             (client, M + "crew-signup", args, signup, "post"),
             (client, M + "crew-signup", args, {}, "get"),
             (second_client, M + "crew-withdraw", args, {}, "post")]
    def outsider():
        for _, name, kwargs, body, method in calls[:4]:
            event_outsider(foreign, native, name, kwargs, body, method)  # 506/494/524
    def restored():
        own = exact(send(client, M + "crew-signup", args, method="get"))["crew"]
        assert (own["id"], own["state"], own["crew_role"]) == (crew.pk, "removed", "Front desk")
        # New signup is real, independent of the retained removed row.
        new = exact(send(client, M + "crew-signup", args, signup), 201)["crew"]
        new_args = {**args, "crew_id": new["id"]}
        new_decision = {"approve": True, "expected_version": new["version"]}
        exact(send(staff, A + "crew-decide", new_args, new_decision))
        previous = type(crew).objects.get(pk=crew.pk)
        rejoined = type(crew).objects.get(pk=new["id"])
        assert (previous.state, previous.registration_id, previous.version) == ("removed", None, crew.version + 1)
        assert (rejoined.state, rejoined.registration_id, rejoined.registration.status) == (
            "approved", registration_id, "registered")
        assert apps.get_model("events", "EventRegistration").objects.filter(event=event, member=user).count() == 1
        assert type(crew).objects.filter(registration_id=registration_id).count() == 1
        assert type(crew).objects.filter(event=event, member=user).count() == 2
        updates = audit(space, "event.crew.updated", previous, count=2)
        assert updates.get(meta__fields=["registration"]).meta == {
            "event_id": event.pk, "crew_id": previous.pk, "fields": ["registration"]}
        assert audit(space, "event.crew.place_created", rejoined).meta == {
            "event_id": event.pk, "crew_id": rejoined.pk, "state": "approved", "registration_id": registration_id}
        audit(space, "event.crew.approved", rejoined)
        before_replay = domain_snapshot()
        with no_domain_writes():
            repeated = exact(send(staff, A + "crew-decide", new_args, new_decision), 409, "stale_version")
            assert repeated["current_version"] == rejoined.version
            exact(send(staff, A + "crew-decide", new_args,
                {"approve": True, "expected_version": rejoined.version}), 409, "invalid_transition")
        assert domain_snapshot() == before_replay
        exact(send(staff, A + "crew-detail", new_args,
             {"expected_version": new["version"] + 1, "crew_role": "Restored desk"}, "patch"))
        exact(send(staff, A + "crew-reorder", args, {"ids": [new["id"], crew.pk, withdrawn_crew.pk]}))
        exact(send(staff, A + "crew-remove", new_args))
        exact(send(second_client, M + "crew-signup", args, signup), 201)
        exact(send(second_client, M + "crew-withdraw", args))
    off_restore(space, key, [(lambda fresh, c=c, n=n, a=a, b=b, m=m: send(c, n, a, b, m),
        (404, "module_disabled" if key == "events" and n.startswith(A) else "not_found"))
        for c, n, a, b, m in calls], outsider=outsider, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.crew", "events.crew_kinds"])
def test_public_crew_is_opt_in_and_crew_kind_is_projection_policy(native, key):
    from tests.events.ticketing_helpers import account
    space, _, _, rows = world(native)
    public_viewer = member_client(account("a4-public-crew-viewer"), native)
    event, user = rows["event"], rows["membership"].user
    apps.get_model("events", "EventParticipationSettings").objects.update_or_create(event=event,
        defaults={"makerspace": space, "crew_public_section": True})
    apps.get_model("makerspaces", "AccountProfile").objects.update_or_create(user=user,
        defaults={"public_visible": True, "public_consented_at": timezone.now()})
    apps.get_model("makerspaces", "PublicHandle").objects.create(
        user=user, handle="a4-crew-holder", changed_at=timezone.now())
    crew = apps.get_model("events", "EventCrewMember").objects.create(event=event, makerspace=space,
        member=user, state="approved", crew_role="Mentor", kind="mentor", show_publicly=True)
    args, name = {"public_token": event.public_token}, "events-programme-public-crew"
    def check(enabled):
        # 486/494: open public projection has no actor-standing requirement.
        result = exact(send(public_viewer, name, args, method="get"))
        expected = [] if not enabled and key != "events.crew_kinds" else [{
            "handle": "a4-crew-holder", "display_name": user.display_name or user.username,
            "crew_role": "Mentor", "kind": "mentor" if enabled else None}]
        assert result == expected
    check(True)
    before = domain_snapshot()
    field, original = disable(space, key)
    with no_domain_writes():
        check(False)
    assert domain_snapshot() == before
    restore(space, field, original)
    with no_domain_writes():
        check(True)
    assert type(crew).objects.get(pk=crew.pk).show_publicly is True
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
def test_crew_kind_field_policy_refuses_a_change_off_but_allows_other_labels(native):
    space, client, foreign, rows = world(native)
    crew = apps.get_model("events", "EventCrewMember").objects.create(event=rows["event"], makerspace=space,
        member=rows["membership"].user, state="approved", crew_role="Helper")
    args = {"pk": rows["event"].pk, "crew_id": crew.pk}
    name = A + "crew-detail"
    result = exact(send(client, name, args, {"expected_version": 1, "kind": "mentor"}, "patch"))
    assert (result["id"], result["version"], result["kind"]) == (crew.pk, 2, "mentor")
    audit(space, "event.crew.updated", crew)
    body = {"expected_version": 2, "kind": "judge"}
    field, original = disable(space, "events.crew_kinds")
    before = domain_snapshot()
    with no_domain_writes():
        exact(send(client, name, args, body, "patch"), 400, "crew_kinds_disabled")
    event_outsider(foreign, native, name, args, body, "patch")  # 506/494/524
    assert domain_snapshot() == before
    # A different field still has its actual consumer effect while kinds are off.
    exact(send(client, name, args, {"expected_version": 2, "crew_role": "Desk"}, "patch"))
    crew.refresh_from_db()
    assert (crew.kind, crew.crew_role) == ("mentor", "Desk")
    restore(space, field, original)
    exact(send(client, name, args, {"expected_version": 3, "kind": "judge"}, "patch"))
    crew.refresh_from_db()
    assert (crew.kind, crew.version) == ("judge", 4)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.crew"])
def test_crew_signup_is_an_active_account_link_without_host_membership(native, key):
    from tests.events.ticketing_helpers import account
    space, _, _, rows = world(native)
    event = rows["event"]
    # The link serves whoever could register (aud-security-3 LES-F1); an accounts event admits non-members.
    space.enabled_features = sorted({*space.enabled_features, "events.account_registration"})
    space.save(update_fields=["enabled_features"])
    event.registration_audience = "accounts"
    event.save(update_fields=["registration_audience"])
    apps.get_model("events", "EventParticipationSettings").objects.update_or_create(event=event,
        defaults={"makerspace": space, "crew_signup_open": True, "crew_approval_required": True})
    user, peer = account("a4-crew-prospect"), account("a4-crew-unrelated")
    client, other = member_client(user, native), member_client(peer, native)
    args, signup, withdraw = {"pk": event.pk}, M + "crew-signup", M + "crew-withdraw"
    body = {"crew_role": "Account-only helper"}
    result = exact(send(client, signup, args, body), 201)
    crew = apps.get_model("events", "EventCrewMember").objects.get(pk=result["crew"]["id"])
    assert (crew.member_id, crew.state) == (user.pk, "applied")
    exact(send(client, withdraw, args))
    crew.refresh_from_db()
    assert crew.state == "withdrawn"
    audit(space, "event.crew.signed_up", crew)
    audit(space, "event.crew.withdrawn", crew)
    def outsider():
        # 486/494 personal account utility: no other person's crew row appears.
        from apps.makerspaces.platform import feature_enabled
        with no_domain_writes():
            response = send(other, signup, args, method="get")
            if feature_enabled(space, "events.crew"):
                assert exact(response)["crew"] is None
            else:
                exact(response, 404, "not_found")
            exact(send(other, withdraw, args), 404, "not_found")
    def restored():
        own = exact(send(client, signup, args, method="get"))["crew"]
        assert (own["id"], own["state"]) == (crew.pk, "withdrawn")
        again = exact(send(client, signup, args, body), 201)
        assert again["crew"]["id"] != crew.pk
        exact(send(client, withdraw, args))
    off_restore(space, key, [lambda fresh: send(client, signup, args, body),
        lambda fresh: send(client, signup, args, method="get"), lambda fresh: send(client, withdraw, args)],
        outsider=outsider, restored=restored)
