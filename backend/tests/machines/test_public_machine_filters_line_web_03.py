"""line-web-03-r2 F1 (decision 2100): public machine filters apply before pagination."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.forms_quiz.models import Quiz
from apps.machines.models import Machine, MachineType
from apps.makerspaces.models import Makerspace

pytestmark = pytest.mark.django_db


def world(slug, *features):
    space = Makerspace.objects.create(name=slug, slug=slug, public_inventory_enabled=True)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"machines"})
    space.enabled_features = sorted(set(space.enabled_features or []) | set(features))
    space.save(update_fields=["enabled_modules", "enabled_features"])
    laser = MachineType.objects.create(makerspace=space, slug=f"{slug}-laser", name="Laser")
    drill = MachineType.objects.create(makerspace=space, slug=f"{slug}-drill", name="Drill")
    # 29 lasers fill page 1 and spill onto page 2; the one drill sorts last, onto page 2.
    for index in range(29):
        Machine.objects.create(makerspace=space, machine_type=laser, name=f"A laser {index:02d}", is_public=True)
    drill_machine = Machine.objects.create(makerspace=space, machine_type=drill, name="Z drill", is_public=True)
    return space, laser, drill, drill_machine


def get(name, space, **params):
    return APIClient().get(reverse(name, kwargs={"makerspace_slug": space.slug}), params)


@pytest.mark.parametrize("name", ["public-machines", "public-machine-details"])
def test_kind_filter_returns_a_page_two_match_on_page_one(name):
    space, *_ = world(f"filters-{name}", "machines.public_detail")
    unfiltered = get(name, space)
    assert unfiltered.status_code == 200 and unfiltered.data["count"] == 30
    assert "Z drill" not in [row["name"] for row in unfiltered.data["results"]]
    assert unfiltered.data["kinds"] == [{"name": "Drill", "icon": ""}, {"name": "Laser", "icon": ""}]

    filtered = get(name, space, kind="Drill", page=1)
    assert filtered.status_code == 200
    assert filtered.data["count"] == 1
    assert [row["name"] for row in filtered.data["results"]] == ["Z drill"]
    # The kind buttons still list every kind while one is selected.
    assert [kind["name"] for kind in filtered.data["kinds"]] == ["Drill", "Laser"]


@pytest.mark.parametrize("catalogue", [True, False], ids=["catalogue-on", "catalogue-off"])
def test_the_page_says_whether_access_has_to_be_given_and_the_filter_agrees(catalogue):
    # Decision 319: access grants replaced certifications. A machine is free only if it is open to all members
    # and asks for no test. The hardware catalogue switch has no say in it.
    space, _, _, drill = world(f"filters-access-{catalogue}".lower(), "machines.public_detail")
    Makerspace.objects.filter(pk=space.pk).update(public_inventory_enabled=catalogue)
    Machine.objects.filter(makerspace=space).update(public_fields=["training"], open_to_all_members=True)
    quiz = Quiz.objects.create(makerspace=space, title="Drill test", schema={})
    for change, needed in (({"open_to_all_members": True}, False), ({"open_to_all_members": False}, True),
                           ({"open_to_all_members": True, "required_quiz": quiz}, True)):
        Machine.objects.filter(pk=drill.pk).update(**change)
        yes, no = (get("public-machine-details", space, training_required=value) for value in ("true", "false"))
        assert (yes.data["count"], no.data["count"]) == ((1, 29) if needed else (0, 30))
        assert [(row["name"], row["training_required"]) for row in yes.data["results"]] == (
            [("Z drill", True)] if needed else [])
        one = APIClient().get(reverse("public-machine-detail", args=[space.slug, drill.pk]))
        assert one.data["training_required"] is needed
        # Only whether access is needed is public, never the setting, the test or a person.
        assert not {"open_to_all_members", "required_quiz", "access_grants"} & set(one.data)
    # A machine that does not publish it matches neither value and says nothing.
    Machine.objects.filter(pk=drill.pk).update(public_fields=[])
    assert get("public-machine-details", space, training_required="true").data["count"] == 0
    assert get("public-machine-details", space, training_required="false").data["count"] == 29
    space.refresh_from_db()
    space.enabled_modules = [key for key in space.enabled_modules if key != "machines"]
    space.save(update_fields=["enabled_modules"])
    assert get("public-machine-details", space, training_required="true").status_code == 404


def test_invalid_filters_are_refused_and_no_filters_keep_todays_answer():
    space, *_ = world("filters-invalid", "machines.public_detail")
    assert get("public-machine-details", space, training_required="maybe").status_code == 400
    assert get("public-machines", space, kind="x" * 201).status_code == 400
    assert get("public-machines", space, kind="Nothing").data["count"] == 0
    assert get("public-machines", space, kind="  ").data["count"] == 30
