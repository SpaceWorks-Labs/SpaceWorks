"""Resolver precedence is a classification, never permission to bind another URL."""
from dataclasses import replace

import pytest
from django.http import HttpResponse
from django.test import override_settings
from django.urls import path, resolve

from tests.census.adapters.d10_protocols import assert_binding, non_drf_mounts

pytestmark = pytest.mark.area_api_contract


def first(request):
    return HttpResponse("first")


def shadowed(request):
    return HttpResponse("shadowed")


urlpatterns = [path("same/", first, name="first"), path("same/", shadowed, name="shadowed")]


@override_settings(ROOT_URLCONF=__name__)
def test_shadowed_mount_asserts_the_earlier_identical_mount_and_keeps_both_declarations():
    # Inspect this synthetic resolver without replacing the cached product census.
    mounts = non_drf_mounts.__wrapped__()
    by_name = {mount.name: mount for mount in mounts}
    assert set(by_name) == {"first", "shadowed"}
    assert (by_name["first"].position, by_name["shadowed"].position) == (0, 1)
    match = resolve("/same/")
    assert (match.func, match.view_name) == (first, "first")
    assert assert_binding(by_name["first"], match, mounts) is by_name["first"]
    assert assert_binding(by_name["shadowed"], match, mounts) is by_name["first"]


@pytest.mark.parametrize("error", ["different_path", "later_winner", "unregistered_winner"])
@override_settings(ROOT_URLCONF=__name__)
def test_shadow_classification_refuses_a_different_or_unregistered_target(error):
    mounts = non_drf_mounts.__wrapped__()
    by_name = {mount.name: mount for mount in mounts}
    winner, candidate = by_name["first"], by_name["shadowed"]
    if error == "different_path":
        winner = replace(winner, template="/other/")
    elif error == "later_winner":
        winner = replace(winner, position=candidate.position + 1)
    else:
        winner = replace(winner, callback=shadowed)
    match = resolve("/same/")
    with pytest.raises(AssertionError) as failure:
        assert_binding(candidate, match, (winner, candidate))
    # tests/census/test_role_matrix_census_D07.py registers tests.census.adapters for assertion rewriting, so when it
    # is collected first pytest appends its "assert 0 == 1" explanation after the message. The identifying tuple is the
    # message's first line either way (decision 1537).
    expected = (candidate.key, "first", "Not an earlier identical mount")
    assert str(failure.value).splitlines()[0] == repr(expected)
