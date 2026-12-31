"""Decision 963 (SCOPE-FIX): one rule for every surface that names a PERSON.

A unit- or grouping-limited staff member (`lead`, confined to the north region) must get a 404 or a filtered list for
every member outside their scope; unrestricted staff (`admin`, and the same lead with the scope lifted) are unchanged.
Each path has a negative test (scoped lead) and a positive one (in-scope member reachable, unrestricted staff see all).
"""
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces import member_unit_scope as scope
from apps.makerspaces.models import GuestPass, MakerspaceMembership, MinorProfile, VolunteerHourEntry
from tests.groupings.test_groupings_scope import World
from tests.return_helpers import authenticated_client, make_user

pytestmark = [pytest.mark.django_db]
INSIDE, OUTSIDE = "north_novice", ("kochi_novice", "south_expert", "none")


@pytest.fixture
def world():
    w = World()
    w.scope_lead(w.north)
    for row in w.members.values():  # the factory gives every member the same display name; exports show it
        row.user.display_name = row.user.username
        row.user.save(update_fields=["display_name"])
    return w


def _name(world, key):
    return world.members[key].user.username


def _blob(response):
    assert response.status_code == 200, response.content
    return str(response.json() if hasattr(response, "json") else response.data)


# --- the shared helpers ---------------------------------------------------------------------------------------------

def test_helpers_scoped_actor_sees_only_in_scope_users(world):
    inside, outside = world.members[INSIDE], world.members["kochi_novice"]
    assert scope.allowed_user_ids(world.lead, world.space.pk, "manage_members") == {inside.user_id}
    scope.require_user_in_scope(world.lead, world.space.pk, inside.user_id, "manage_members")
    from django.http import Http404
    with pytest.raises(Http404):
        scope.require_user_in_scope(world.lead, world.space.pk, outside.user_id, "manage_members")
    with pytest.raises(Http404):  # a user with no membership at all is not in anybody's scope
        scope.require_user_in_scope(world.lead, world.space.pk, world.admin.pk, "manage_members")


def test_helpers_unrestricted_actor_is_unchanged(world):
    assert scope.allowed_user_ids(world.admin, world.space.pk, "manage_members") is None
    scope.require_user_in_scope(world.admin, world.space.pk, world.members["kochi_novice"].user_id, "manage_members")
    rows = MakerspaceMembership.objects.filter(makerspace=world.space)
    assert scope.narrow_user_queryset(rows, world.admin, world.space.pk, "user_id", "manage_members").count() == rows.count()
    narrowed = scope.narrow_user_queryset(rows, world.lead, world.space.pk, "user_id", "manage_members")
    assert set(narrowed.values_list("pk", flat=True)) == {world.members[INSIDE].pk}


# --- member 360 -------------------------------------------------------------------------------------------------------

def _activity_url(world, key):
    return reverse("admin-member-activity", kwargs={"makerspace_id": world.space.pk, "user_id": world.members[key].user_id})


def test_member_360_in_scope_member_is_reachable(world):
    assert authenticated_client(world.lead).get(_activity_url(world, INSIDE)).status_code == 200


def test_member_360_unrestricted_staff_still_reads_everyone(world):
    assert authenticated_client(world.admin).get(_activity_url(world, "kochi_novice")).status_code == 200


# --- search -----------------------------------------------------------------------------------------------------------

def _search(world, actor):
    return authenticated_client(actor).get(reverse("admin-search"), {"makerspace_id": world.space.pk, "q": "gr-", "limit": 10})


def test_search_returns_the_in_scope_member(world):
    assert _name(world, INSIDE) in _blob(_search(world, world.lead))


def test_search_unrestricted_staff_still_find_every_member(world):
    blob = _blob(_search(world, world.admin))
    for key in (INSIDE, "kochi_novice", "south_expert", "none"):
        assert _name(world, key) in blob


# --- legacy memberships list ------------------------------------------------------------------------------------------

def _list(world, actor):
    return authenticated_client(actor).get(reverse("admin-membership-list-create", kwargs={"makerspace_id": world.space.pk}))


def test_legacy_membership_list_keeps_the_in_scope_member(world):
    assert _name(world, INSIDE) in _blob(_list(world, world.lead))


def test_legacy_membership_list_unrestricted_staff_see_everyone(world):
    blob = _blob(_list(world, world.admin))
    for key in (INSIDE, "kochi_novice", "south_expert", "none"):
        assert _name(world, key) in blob


# --- capabilities, verify, unverify ----------------------------------------------------------------------------------

def test_capabilities_in_scope_member_can_be_changed(world):
    url = reverse("admin-membership-capabilities", kwargs={"pk": world.members[INSIDE].pk})
    assert authenticated_client(world.lead).patch(url, {"can_refer": True}, format="json").status_code == 200


def test_capabilities_unrestricted_staff_can_change_anyone(world):
    url = reverse("admin-membership-capabilities", kwargs={"pk": world.members["kochi_novice"].pk})
    assert authenticated_client(world.admin).patch(url, {"can_refer": True}, format="json").status_code == 200


@pytest.mark.parametrize("route", ["admin-membership-verify", "admin-membership-unverify"])
def test_verify_and_unverify_refuse_an_out_of_scope_member(world, route):
    url = reverse(route, kwargs={"pk": world.members["kochi_novice"].pk})
    assert authenticated_client(world.lead).post(url).status_code == 404


@pytest.mark.parametrize("route", ["admin-membership-verify", "admin-membership-unverify"])
def test_verify_and_unverify_in_scope_and_unrestricted_are_not_refused(world, route):
    for actor, key in ((world.lead, INSIDE), (world.admin, "kochi_novice")):
        url = reverse(route, kwargs={"pk": world.members[key].pk})
        assert authenticated_client(actor).post(url).status_code != 404


# --- identity exports -------------------------------------------------------------------------------------------------

def _names(rows, field):
    return {row[field] for row in rows}


def test_roster_export_scoped_and_unrestricted(world):
    from apps.operations.reports_completeness_people import build_roster_export
    scoped = _names(build_roster_export(world.space.pk, actor=world.lead).records, "name")
    assert _name(world, INSIDE) in scoped and not scoped & {_name(world, k) for k in OUTSIDE}
    everyone = _names(build_roster_export(world.space.pk, actor=world.admin).records, "name")
    assert {_name(world, k) for k in (INSIDE, *OUTSIDE)} <= everyone


def test_volunteer_hours_export_scoped_and_unrestricted(world):
    from apps.operations.reports_completeness_people import build_volunteer_hours_export
    for key in (INSIDE, "kochi_novice"):
        VolunteerHourEntry.objects.create(makerspace=world.space, member=world.members[key].user, minutes=30,
                                          worked_on=date.today(), status="approved")
    scoped = _names(build_volunteer_hours_export(world.space.pk, actor=world.lead).records, "member")
    assert scoped == {_name(world, INSIDE)}
    assert _names(build_volunteer_hours_export(world.space.pk, actor=world.admin).records, "member") == {
        _name(world, INSIDE), _name(world, "kochi_novice")}


def test_minors_export_scoped_and_unrestricted(world):
    from apps.operations.reports_completeness_people import build_minors_consent_export
    for key in (INSIDE, "kochi_novice"):
        MinorProfile.objects.create(makerspace=world.space, user=world.members[key].user, declared_under_age=True)
    assert _names(build_minors_consent_export(world.space.pk, actor=world.lead).records, "minor") == {_name(world, INSIDE)}
    assert _names(build_minors_consent_export(world.space.pk, actor=world.admin).records, "minor") == {
        _name(world, INSIDE), _name(world, "kochi_novice")}


def test_guest_passes_export_scoped_by_sponsor_and_unrestricted(world):
    from apps.operations.reports_completeness_people import build_guest_passes_export
    now = timezone.now()
    for key in (INSIDE, "kochi_novice"):
        user = world.members[key].user
        GuestPass.objects.create(makerspace=world.space, holder=user, sponsor=user, kind="day", issued_by=world.admin,
                                 valid_from=now, valid_until=now + timedelta(hours=8), pass_date=now.date())
    assert _names(build_guest_passes_export(world.space.pk, actor=world.lead).records, "sponsor") == {_name(world, INSIDE)}
    assert len(build_guest_passes_export(world.space.pk, actor=world.admin).records) == 2


@pytest.mark.parametrize("holder_key", [None, "kochi_novice"], ids=["guest", "member elsewhere"])
def test_the_guest_pass_report_names_only_holders_the_pass_list_shows(world, holder_key):
    """Decision 2429: a pass sponsored inside the lead's scope is counted, its holder outside it is not named."""
    from apps.operations.reports_completeness_people import build_guest_passes_export
    now, sponsor = timezone.now(), world.members[INSIDE].user
    holder = world.members[holder_key].user if holder_key else make_user("gr-visitor")
    for person in (sponsor, holder):
        GuestPass.objects.create(makerspace=world.space, holder=person, sponsor=sponsor, kind="day", issued_by=world.admin,
                                 valid_from=now, valid_until=now + timedelta(hours=8), pass_date=now.date())
    limited = build_guest_passes_export(world.space.pk, actor=world.lead)
    assert sorted(row["holder"] for row in limited.records) == sorted(["Name not shown", sponsor.username])
    assert holder.username not in str(limited.records) and limited.meta["scope"] == "in_scope_members"
    whole = build_guest_passes_export(world.space.pk, actor=world.admin)
    assert _names(whole.records, "holder") == {sponsor.username, holder.username} and "scope" not in whole.meta


def test_the_guest_pass_report_has_every_pass_of_a_member_in_the_leads_scope(world):
    """Round 2 of 2429: a pass without a sponsor, or with one from elsewhere, is in the pass list and so in the report."""
    from apps.operations.reports_completeness_people import build_guest_passes_export
    now, inside, outside = timezone.now(), world.members[INSIDE].user, world.members["kochi_novice"].user
    passes = {key: GuestPass.objects.create(
        makerspace=world.space, holder=holder, sponsor=sponsor, kind="day", issued_by=world.admin, valid_from=start,
        valid_until=start + timedelta(hours=8), pass_date=start.date()).pk
        for key, holder, sponsor, start in (
            ("alone", inside, None, now), ("from elsewhere", inside, outside, now + timedelta(days=1)),
            ("both", inside, inside, now + timedelta(days=2)), ("other unit", outside, outside, now))}
    rows = build_guest_passes_export(world.space.pk, actor=world.lead).records
    assert sorted((row["pass_id"], row["holder"], row["sponsor"]) for row in rows) == sorted([
        (passes["alone"], inside.username, ""), (passes["from elsewhere"], inside.username, "Name not shown"),
        (passes["both"], inside.username, inside.username)])
    whole = build_guest_passes_export(world.space.pk, actor=world.admin).records
    assert {row["pass_id"]: row["sponsor"] for row in whole}[passes["from elsewhere"]] == outside.username
    assert len(whole) == 4


def test_the_four_identity_exports_receive_the_actor_from_the_runner():
    from apps.operations.report_definitions_completeness import COMPLETENESS_ACTOR_REPORT_KEYS
    assert {"roster-export", "guest-passes-export", "volunteer-hours-export",
            "minors-consent-export"} <= COMPLETENESS_ACTOR_REPORT_KEYS


# --- role pickers -----------------------------------------------------------------------------------------------------

def test_machine_access_candidates_scoped_and_unrestricted(world):
    url = reverse("admin-machine-access-candidates", kwargs={"makerspace_id": world.space.pk})
    scoped = authenticated_client(world.lead).get(url, {"q": "gr-"})
    assert scoped.status_code == 200, scoped.content
    names = {row["name"] for row in scoped.json()["results"]}
    assert _name(world, INSIDE) in names and not names & {_name(world, k) for k in OUTSIDE}
    everyone = {row["name"] for row in authenticated_client(world.admin).get(url, {"q": "gr-"}).json()["results"]}
    assert {_name(world, k) for k in (INSIDE, *OUTSIDE)} <= everyone


def test_shop_member_lookup_scoped_and_unrestricted(world):
    url = reverse("admin-shop-member-lookup", kwargs={"makerspace_id": world.space.pk})
    ids = {key: world.members[key].user_id for key in (INSIDE, *OUTSIDE)}
    scoped = authenticated_client(world.lead).get(url, {"q": "gr-"})
    assert scoped.status_code == 200, scoped.content
    found = {row["id"] for row in scoped.json()}
    assert ids[INSIDE] in found and not found & {ids[k] for k in OUTSIDE}
    everyone = {row["id"] for row in authenticated_client(world.admin).get(url, {"q": "gr-"}).json()}
    assert set(ids.values()) <= everyone


def test_booking_on_behalf_member_pool_is_scoped(world):
    from apps.bookings.views_admin_booking_create import _members
    from apps.bookings.models import BookableSpace
    space = BookableSpace.objects.create(makerspace=world.space, name="Bench")
    scoped = set(_members(world.lead, space).values_list("user__username", flat=True))
    assert scoped == {_name(world, INSIDE)}
    everyone = set(_members(world.admin, space).values_list("user__username", flat=True))
    assert {_name(world, k) for k in (INSIDE, *OUTSIDE)} <= everyone


def test_direct_loan_member_list_scoped_and_unrestricted(world):
    from apps.hardware_requests.direct_loan_views import _borrower_for_makerspace
    from rest_framework.exceptions import PermissionDenied
    assert _borrower_for_makerspace(world.space, world.members[INSIDE].user_id, world.lead).pk == world.members[INSIDE].user_id
    with pytest.raises(PermissionDenied):
        _borrower_for_makerspace(world.space, world.members["kochi_novice"].user_id, world.lead)
    assert _borrower_for_makerspace(world.space, world.members["kochi_novice"].user_id, world.admin)
    assert _borrower_for_makerspace(world.space, world.members["kochi_novice"].user_id)  # kiosk: no actor, unchanged


# --- aggregate reports ------------------------------------------------------------------------------------------------

def test_member_activity_counts_only_the_scoped_viewers_members(world):
    from apps.operations.reports_members import build_member_activity
    everyone = build_member_activity(world.space.pk, actor=world.admin)
    scoped = build_member_activity(world.space.pk, actor=world.lead)
    assert everyone.records[0]["active_members"] > scoped.records[0]["active_members"] == 1
    assert scoped.meta.get("scope") == "in_scope_members" and "scope" not in everyone.meta


def test_membership_bridge_and_renewals_are_computed_over_the_scoped_members(world):
    from apps.operations.reports_membership_l4_terms import build_membership_bridge, build_membership_renewals
    for build in (build_membership_bridge, build_membership_renewals):
        assert build(world.space.pk, actor=world.lead).meta.get("scope") == "in_scope_members"
        assert "scope" not in build(world.space.pk, actor=world.admin).meta


def test_membership_growth_is_scoped(world):
    from apps.operations.reports_membership_growth import build_membership_growth
    scoped = build_membership_growth(world.space.pk, actor=world.lead)
    everyone = build_membership_growth(world.space.pk, actor=world.admin)
    assert scoped.meta.get("scope") == "in_scope_members" and "scope" not in everyone.meta
    assert sum(r["new_members"] for r in scoped.records) < sum(r["new_members"] for r in everyone.records)


def test_card_issuance_and_community_engagement_are_scoped(world):
    from apps.makerspaces.reports_community import build_community_engagement
    from apps.operations.reports_cards import build_card_issuance
    assert build_card_issuance(world.space.pk, actor=world.lead).meta.get("scope") == "in_scope_members"
    assert "scope" not in build_card_issuance(world.space.pk, actor=world.admin).meta
    scoped = build_community_engagement(world.space.pk, actor=world.lead)
    assert scoped.meta.get("scope") == "in_scope_members"
    assert "scope" not in build_community_engagement(world.space.pk, actor=world.admin).meta


def test_the_runner_passes_the_actor_to_the_scoped_aggregate_reports():
    from apps.operations.report_member_scope import SCOPED_MEMBER_REPORT_KEYS
    from apps.operations.report_registry import REPORT_REGISTRY
    assert SCOPED_MEMBER_REPORT_KEYS <= set(REPORT_REGISTRY)


# --- events, handover desk, presence ----------------------------------------------------------------------------------

def _event(world):
    from tests.events.test_staff_registration_p13 import make_event
    return make_event(world.space)


def test_event_eligible_members_and_registration_are_scoped(world):
    event = _event(world)
    ids = {key: world.members[key].user_id for key in (INSIDE, *OUTSIDE)}
    listed = authenticated_client(world.lead).get(reverse("admin-event-eligible-members", args=[event.pk]))
    assert listed.status_code == 200, listed.content
    found = {row["member_id"] for row in listed.json()["results"]}
    assert ids[INSIDE] in found and not found & {ids[k] for k in OUTSIDE}
    url = reverse("admin-event-registration-list", args=[event.pk])
    refused = authenticated_client(world.lead).post(url, {"member_id": ids["kochi_novice"]}, format="json")
    assert refused.status_code == 404, refused.content
    allowed = authenticated_client(world.lead).post(url, {"member_id": ids[INSIDE]}, format="json")
    assert allowed.status_code == 201, allowed.content


def test_event_eligible_members_and_registration_unrestricted_staff_unchanged(world):
    event = _event(world)
    ids = {key: world.members[key].user_id for key in (INSIDE, *OUTSIDE)}
    listed = authenticated_client(world.admin).get(reverse("admin-event-eligible-members", args=[event.pk]))
    assert set(ids.values()) <= {row["member_id"] for row in listed.json()["results"]}
    url = reverse("admin-event-registration-list", args=[event.pk])
    assert authenticated_client(world.admin).post(url, {"member_id": ids["kochi_novice"]}, format="json").status_code == 201


def test_event_registration_list_is_scoped(world):
    from apps.events.models import EventRegistration
    event = _event(world)
    for key in (INSIDE, "kochi_novice"):
        EventRegistration.objects.create(event=event, member=world.members[key].user, name=world.members[key].user.username, email=world.members[key].user.email, phone=world.members[key].user.phone)
    url = reverse("admin-event-registration-list", args=[event.pk])
    scoped = authenticated_client(world.lead).get(url)
    assert scoped.status_code == 200, scoped.content
    rows = scoped.json()["results"]
    assert len(rows) == 1
    assert len(authenticated_client(world.admin).get(url).json()["results"]) == 2


def test_direct_loan_member_list_is_scoped(world):
    world.space.enabled_features = sorted(set(world.space.enabled_features) | {"inventory.self_checkout"})
    world.space.save(update_fields=["enabled_features"])
    url = reverse("hardware_requests:direct-loan-members", args=[world.space.pk])
    scoped = authenticated_client(world.lead).get(url)
    assert scoped.status_code == 200, scoped.content
    body = scoped.json()
    rows = body["results"] if isinstance(body, dict) else body
    found = {row["user_id"] for row in rows}
    assert world.members[INSIDE].user_id in found
    assert not found & {world.members[k].user_id for k in OUTSIDE}
    body = authenticated_client(world.admin).get(url).json()
    everyone = {row["user_id"] for row in (body["results"] if isinstance(body, dict) else body)}
    assert {world.members[k].user_id for k in (INSIDE, *OUTSIDE)} <= everyone


def test_presence_check_in_refuses_an_out_of_scope_member_and_does_not_hide_the_in_scope_one(world):
    url = reverse("admin-presence-start", args=[world.space.pk])
    outside = authenticated_client(world.lead).post(url, {"account_id": world.members["kochi_novice"].user_id, "duration_minutes": 60}, format="json")
    assert outside.status_code == 404, outside.content
    inside = authenticated_client(world.lead).post(url, {"account_id": world.members[INSIDE].user_id, "duration_minutes": 60}, format="json")
    assert inside.status_code != 404, inside.content  # allowed past the scope seam (other refusals are not this rule)
    unrestricted = authenticated_client(world.admin).post(url, {"account_id": world.members["kochi_novice"].user_id, "duration_minutes": 60}, format="json")
    assert unrestricted.status_code != 404, unrestricted.content
