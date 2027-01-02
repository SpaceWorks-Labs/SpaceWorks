"""SECFIX-JOIN (decision 987): failing-first proofs for the review findings that had no test of their own."""
from types import SimpleNamespace

import pytest
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from tests.makerspaces.test_join_order_975 import features_on, world
from tests.showcase.conftest import *  # noqa: F401,F403 -- fixtures: ada, grace, spaces
from tests.showcase.conftest import client_for

pytestmark = pytest.mark.django_db
PROJECTS = "/api/v1/member/projects"
NOTICES = "/api/v1/member/project-notices"


def _project(ada):
    created = client_for(ada).post(PROJECTS, {"title": "Mine", "public_visible": True}, format="json")
    return f"{PROJECTS}/{created.data['id']}", created.data["id"]


# -- F-4 ---------------------------------------------------------------------------------------------------------------

def test_added_adult_gets_a_notice_and_can_clear_it(ada, grace):
    url, project_id = _project(ada)
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 200
    notices = client_for(grace).get(NOTICES).data
    assert [row["project_id"] for row in notices["added"]] == [project_id]
    assert notices["added"][0]["added_by_name"]  # the screen says who added you
    assert client_for(grace).post(NOTICES).status_code == 204
    assert client_for(grace).get(NOTICES).data["added"] == []


def test_leaving_blocks_the_owner_until_the_person_lifts_it(ada, grace):
    url, _ = _project(ada)
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    client_for(grace).delete(f"{url}/teammates/{grace.pk}")
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 400
    assert client_for(grace).get(NOTICES).data["blocks"][0]["owner_id"] == ada.pk
    assert client_for(grace).get(NOTICES).data["blocks"][0]["owner_name"]
    assert client_for(grace).delete(f"{NOTICES}/blocks/{ada.pk}").status_code == 204
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 200


def test_a_minor_is_invited_not_added_and_acceptance_needs_guardian_consent(ada, grace, monkeypatch):
    from apps.makerspaces import showcase_teammate_consent as consent
    monkeypatch.setattr(consent, "is_minor", lambda person: person.pk == grace.pk)
    url, project_id = _project(ada)
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 200
    assert client_for(grace).get(PROJECTS).data["count"] == 0  # not on their profile
    assert [row["project_id"] for row in client_for(grace).get(NOTICES).data["invites"]] == [project_id]
    monkeypatch.setattr("apps.makerspaces.account_profile_minors.guardian_consented", lambda user: False)
    assert client_for(grace).post(f"{NOTICES}/invites/{project_id}").status_code == 400
    monkeypatch.setattr("apps.makerspaces.account_profile_minors.guardian_consented", lambda user: True)
    assert client_for(grace).post(f"{NOTICES}/invites/{project_id}").status_code == 204
    assert client_for(grace).get(PROJECTS).data["count"] == 1


def test_declining_an_invite_blocks_that_owner(ada, grace, monkeypatch):
    from apps.makerspaces import showcase_teammate_consent as consent
    monkeypatch.setattr(consent, "is_minor", lambda person: True)
    url, project_id = _project(ada)
    client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json")
    assert client_for(grace).delete(f"{NOTICES}/invites/{project_id}").status_code == 204
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 400


def test_owner_adds_are_rate_limited(ada, grace, monkeypatch):
    from apps.makerspaces import showcase_teammate_consent as consent
    monkeypatch.setattr(consent, "ADDS_PER_HOUR", 0)
    url, _ = _project(ada)
    assert client_for(ada).post(f"{url}/teammates", {"account_id": grace.pk}, format="json").status_code == 429


# -- F-5 ---------------------------------------------------------------------------------------------------------------

def test_age_range_never_auto_passes_on_a_self_declared_birth_date():
    from apps.makerspaces import membership_auto_approval as auto
    assert auto._age_range(SimpleNamespace(), None, {"min": 1}) is False


def test_smart_group_condition_ignores_a_revoked_membership():
    from apps.groupings.smart_services import create_smart_group
    from apps.makerspaces import membership_auto_approval as auto
    from apps.makerspaces.models import MakerspaceMembership
    space, actor, applicant, _plan = world("form_first", schema=None)
    features_on(space, "groupings")
    group = create_smart_group(actor, space, name="Everyone", definition={
        "field": "status", "op": "in", "value": ["active", "revoked"]})
    from tests.makerspaces.test_membership_j1 import member_role
    row = MakerspaceMembership.objects.create(makerspace=space, user=applicant, assigned_role=member_role(space),
                                              role="custom")
    MakerspaceMembership.all_tracks.filter(pk=row.pk).update(status="revoked")
    fake = SimpleNamespace(makerspace=space, user=applicant)
    assert auto._smart_group(fake, None, {"smart_group_id": group.pk}) is False


# -- F-6 ---------------------------------------------------------------------------------------------------------------

def test_a_scoped_creator_cannot_mint_a_link_for_a_unit_outside_their_scope(monkeypatch):
    from apps.makerspaces import member_unit_scope as scope
    from apps.makerspaces.membership_invite_links import create_link
    from apps.makerspaces.models_member_units import MemberUnit
    from tests.makerspaces.test_membership_j1 import manager, space
    makerspace = space("secfix-links")
    makerspace.enabled_features = sorted(set(makerspace.enabled_features) | {"membership.units", "membership.admission_tools"})
    makerspace.save(update_fields=["enabled_features", "updated_at"])
    boss = manager(makerspace, "secfix-link-boss")
    unit = MemberUnit.objects.create(makerspace=makerspace, code="ZZZ", slug="zzz", name="Z", path="/ZZZ/")
    monkeypatch.setattr(scope, "unit_in_scope", lambda *a, **k: False)
    with pytest.raises(Http404):
        create_link(boss, makerspace, unit_id=unit.pk)

    def deny(*a, **k):
        raise PermissionDenied()

    monkeypatch.setattr(scope, "require_space_wide", deny)
    with pytest.raises(PermissionDenied):
        create_link(boss, makerspace, plan_id=1)


# -- F-7 ---------------------------------------------------------------------------------------------------------------

def test_organisations_search_source_is_off_when_the_app_is_tombstoned(monkeypatch):
    from apps.admin_api import search_sources_r3
    from tests.makerspaces.test_membership_j1 import manager, space
    makerspace = space("secfix-search")
    boss = manager(makerspace, "secfix-search-boss")
    monkeypatch.setattr("apps.separability.tombstones.app_is_tombstoned", lambda label: label == "organizations")
    monkeypatch.setattr(search_sources_r3.rbac, "can", lambda *a, **k: True)
    hits = []
    search_sources_r3._organizations(hits, boss, makerspace, "any", 5)
    assert hits == []


# -- F-8 ---------------------------------------------------------------------------------------------------------------

def test_application_builder_takes_a_file_question_only_as_a_sensitive_application_file():
    # Decision 989 replaced the F-8 stopgap (builders refused every file question) now that the upload store exists:
    # the builder accepts a file question only in the application context, flagged sensitive, with that purpose.
    from rest_framework import serializers

    from apps.forms_schema.serializers import CustomFormSchemaField
    question = {"id": "doc", "type": "file", "label": "ID", "required": False, "sensitive": True,
                "file": {"purpose": "application_form_file", "max_files": 1, "max_bytes_each": 1000}}
    schema = {"schema_version": 2, "form_id": "f", "revision": 1, "questions": [question]}
    assert CustomFormSchemaField(schema_context="application").to_internal_value(schema)["questions"]
    with pytest.raises(serializers.ValidationError):
        CustomFormSchemaField().to_internal_value(schema)
    with pytest.raises(serializers.ValidationError):
        CustomFormSchemaField(schema_context="application").to_internal_value(
            {**schema, "questions": [{**question, "sensitive": False}]})


# -- F-9 ---------------------------------------------------------------------------------------------------------------

def test_cap_key_collapses_plus_tags_and_gmail_dots():
    from apps.hosting_requests.workflow import cap_key
    assert cap_key("Ada+1@Example.test") == cap_key("ada@example.test")
    assert cap_key("a.d.a+x@gmail.com") == cap_key("ada@googlemail.com")
    assert cap_key("a.da@example.test") != cap_key("ada@example.test")


# -- F-1 / F-2 / F-3 extras --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("pattern", ["(a+)+", "(.*a){10}", r"^(\w+\s?)*$", r"(a)\1", "(?=a)a"])
def test_more_evil_patterns_are_refused(pattern):
    from apps.forms_schema.pattern_safety import is_safe_pattern
    assert not is_safe_pattern(pattern)


@pytest.mark.parametrize("pattern", [r"^[A-Z]{2}-\d{4}$", r"^\+?\d{7,15}$", "^(ab)?c+$"])
def test_ordinary_patterns_stay_legal(pattern):
    from apps.forms_schema.pattern_safety import is_safe_pattern
    assert is_safe_pattern(pattern)


def test_pattern_match_caps_input_length():
    from apps.forms_schema.pattern_safety import MAX_INPUT, safe_fullmatch
    assert safe_fullmatch("a+", "a" * 10) and not safe_fullmatch("a+", "a" * (MAX_INPUT + 1))


def test_per_product_loan_override_is_asked():
    from apps.groupings.models_eligibility import EligibilityPolicy
    from apps.hardware_requests.loan_eligibility import require_loan_eligible
    from tests.makerspaces.test_membership_j1 import space, user
    makerspace = space("secfix-loan")
    EligibilityPolicy.objects.create(makerspace=makerspace, area="loan", item_key="product:77",
                                     rule={"audience": "staff"})
    require_loan_eligible(user("secfix-borrower"), makerspace, [5])  # another product: no rule, allowed
    with pytest.raises(PermissionDenied):
        require_loan_eligible(user("secfix-borrower2"), makerspace, [77])


def test_rejected_card_photo_is_not_on_the_public_verify_page(monkeypatch):
    from apps.card_designs import verification
    card = SimpleNamespace(photo_object_key="k", photo_review_state="rejected")
    monkeypatch.setattr("apps.card_designs.storage.signed_url", lambda key, **kw: "https://signed.test/" + key)
    assert verification._photo_url(card) is None
    card.photo_review_state = "approved"
    assert verification._photo_url(card)
