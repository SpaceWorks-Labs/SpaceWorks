"""Decision 2226: the venue TV names a minor, but shows their project only while a guardian consents."""
import pytest

from apps.makerspaces.minors import publish_terms, record_minor, sign_consent
from apps.makerspaces.models_account_profile import AccountProject
from apps.presence.display import tv_payload

pytestmark = pytest.mark.django_db


def test_a_minors_project_waits_for_guardian_consent(lane):
    child, staff = lane.person("child"), lane.person("staff")
    project = AccountProject.objects.create(profile=lane.profile(child, public=True), title="Rover", public_visible=True)
    lane.check_in(child, status="working", project_id=project.pk)
    record = record_minor(staff, lane.space, child, declared_under_age=True, guardian_name="Grown Up")
    row = tv_payload(lane.space, use_cache=False)[0]
    assert row["display_name"] and "project_title" not in row
    publish_terms(staff, lane.space, "Consent text", "v1")
    sign_consent(staff, record, "Grown Up", accepted=True, method="staff_recorded")
    assert tv_payload(lane.space, use_cache=False)[0]["project_title"] == "Rover"
