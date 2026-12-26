"""line-web-03-r2 F1 (decision 2100): public machine filters apply before pagination."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.machines.models import CertificationType, Machine, MachineType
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


def test_training_filter_applies_before_pagination_and_reads_retired_certifications_as_off():
    # Decision 319: certifications are retired and always read off, so a kept record requires nothing.
    space, _, drill, drill_machine = world("filters-training", "machines.public_detail", "machines.certifications")
    CertificationType.objects.create(makerspace=space, machine_type=drill, name="Drill induction",
                                     is_required_for_service=True)
    Machine.objects.filter(makerspace=space).update(public_fields=["training"])
    assert get("public-machine-details", space, training_required="true").data["count"] == 0
    free = get("public-machine-details", space, training_required="false", page=2)
    assert free.data["count"] == 30
    assert free.data["results"][-1]["name"] == "Z drill"
    assert {row["training_required"] for row in free.data["results"]} == {False}
    # A machine that does not publish its training rule matches neither value.
    Machine.objects.filter(pk=drill_machine.pk).update(public_fields=[])
    assert get("public-machine-details", space, training_required="true").data["count"] == 0
    assert get("public-machine-details", space, training_required="false").data["count"] == 29


def test_invalid_filters_are_refused_and_no_filters_keep_todays_answer():
    space, *_ = world("filters-invalid", "machines.public_detail")
    assert get("public-machine-details", space, training_required="maybe").status_code == 400
    assert get("public-machines", space, kind="x" * 201).status_code == 400
    assert get("public-machines", space, kind="Nothing").data["count"] == 0
    assert get("public-machines", space, kind="  ").data["count"] == 30
