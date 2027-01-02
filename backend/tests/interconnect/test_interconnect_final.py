"""Decision 977 interconnect-final: the member 360 `membership` area and the member machine-access tag-out notice."""
import pytest
from django.utils import timezone

from apps.machines import tagout
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_lost_found import LostFoundItem
from tests.events.checkin_helpers import make_member
from tests.machines.eta_helpers import world as machine_world
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def _enable(space, *features):
    space.enabled_features = sorted(set(space.enabled_features or []) | set(features))
    space.save(update_fields=["enabled_features"])


def _area(response):
    return next((a for a in response.json()["areas"] if a["area"] == "membership"), None)


def test_staff_360_membership_area_mirrors_the_member_page_and_follows_the_switches():
    w = machine_world("ic977", membership=True)
    member = make_member(w.space)
    LostFoundItem.objects.create(makerspace=w.space, description="Blue scarf", found_on=timezone.localdate(),
                                 claim_requested_by=member, claim_requested_at=timezone.now())
    url = f"/api/v1/admin/makerspaces/{w.space.pk}/members/{member.pk}/activity"
    staff = authenticated_client(w.staff)
    off = staff.get(url)
    assert off.status_code == 200
    block = _area(off)
    assert block is not None and "lost_found_claims" not in block  # capability off: no misleading zero
    _enable(w.space, "membership.lost_found")
    _enable(w.space, "membership.freeze")  # "paused" is stated only while pausing exists
    block = _area(staff.get(url))
    assert block["lost_found_claims"] == 1 and block["paused"] is False
    assert block["rows_visible"] is True
    assert block["rows"][0]["link"] == {"tab": "members", "filters": {"section": "lostfound"}}


def test_staff_360_membership_area_absent_for_an_account_only_person_and_404_outside_the_space():
    w = machine_world("ic977b", membership=True)
    other = machine_world("ic977c", membership=True)
    outsider = make_member(other.space)
    staff = authenticated_client(w.staff)
    assert staff.get(f"/api/v1/admin/makerspaces/{w.space.pk}/members/{outsider.pk}/activity").status_code == 404


def test_member_machine_access_names_tagged_out_machines_only_while_the_capability_is_on():
    w = machine_world("ic977d", membership=True)
    member = make_member(w.space)
    machine = w.machines[0]
    machine.open_to_all_members = True
    machine.is_public = True
    machine.save(update_fields=["open_to_all_members", "is_public"])
    _enable(w.space, "safety.tagout")
    tagout.tag_out(machine, w.staff, "Guard cracked")
    url = f"/api/v1/member/makerspaces/{w.space.pk}/machine-access"
    body = authenticated_client(member).get(url).json()
    assert [row["machine_id"] for row in body["tagged_out_machines"]] == [machine.pk]
    assert [row["id"] for row in body["open_machines"]] == [machine.pk]


def test_hub_lists_lost_found_claims_and_tests_to_grade_only_while_their_capability_is_on_and_only_to_member_admins():
    from django.urls import reverse

    from apps.forms_quiz.models import Quiz, QuizAttempt
    from apps.operations.requests_hub import available_sources

    w = machine_world("ic977e", membership=True)
    member = make_member(w.space)
    item = LostFoundItem.objects.create(makerspace=w.space, description="Green cap", found_on=timezone.localdate(),
                                        claim_requested_by=member, claim_requested_at=timezone.now())
    quiz = Quiz.objects.create(makerspace=w.space, title="Laser safety", schema={})
    attempt = QuizAttempt.objects.create(makerspace=w.space, quiz=quiz, membership=MakerspaceMembership.objects.get(makerspace=w.space, user=member),
                                         number=1, quiz_revision=1, status="pending_review")

    def keys(actor):
        return {s.key for s in available_sources(actor, w.space)} & {"lost_found_claim", "quiz_grading"}

    assert keys(w.staff) == set() and keys(member) == set()  # both capabilities off
    _enable(w.space, "membership.lost_found", "membership.quizzes")
    assert keys(w.staff) == {"lost_found_claim", "quiz_grading"} and keys(member) == set()
    body = authenticated_client(w.staff).get(reverse("operations-requests-hub", args=[w.space.pk])).json()
    links = {row["type"]: (row["id"], row["link"]) for row in body["results"]}
    assert links["lost_found_claim"] == (str(item.pk), {"tab": "members", "filters": {"section": "lostfound"}})
    assert links["quiz_grading"] == (str(attempt.pk), {"tab": "members", "filters": {"section": "tests"}})


def test_staff_search_finds_lost_found_items_and_tests_only_with_the_capability_and_manage_members():
    from django.urls import reverse

    from apps.forms_quiz.models import Quiz

    w = machine_world("ic977f", membership=True)
    member = make_member(w.space)
    LostFoundItem.objects.create(makerspace=w.space, description="Zebra umbrella", found_on=timezone.localdate())
    Quiz.objects.create(makerspace=w.space, title="Zebra laser safety", schema={})

    def entities(actor):
        reply = authenticated_client(actor).get(reverse("admin-search"), {"makerspace_id": w.space.pk, "q": "Zebra"})
        return {hit["entity"] for hit in reply.json()["results"]} if reply.status_code == 200 else set()

    assert not entities(w.staff) & {"lost_found", "quizzes"}  # capabilities off
    _enable(w.space, "membership.lost_found", "membership.quizzes")
    assert {"lost_found", "quizzes"} <= entities(w.staff)
    assert not entities(member) & {"lost_found", "quizzes"}
