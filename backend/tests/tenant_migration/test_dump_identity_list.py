"""The list of people a dump is checked against is made from the rows that really travel. Needs PostgreSQL."""
import pytest

from apps.makerspaces.models import Makerspace, MembershipApplicationFile
from apps.tenant_migration.tenant_dump_source_projection import project_makerspace_source
from tests.account_split.sweep_helpers import create_test_user

pytestmark = pytest.mark.django_db


def test_the_identity_list_holds_only_people_whom_the_dump_still_names():
    """The finished dump is checked against this list: a name left out of the rows but not of the list stops it."""
    space = Makerspace.objects.create(name="Closure kept", slug="closure-kept")
    applicant, archiver = (create_test_user(username=f"closure-{name}") for name in ("applicant", "archiver"))
    MembershipApplicationFile.objects.create(
        makerspace=space, owner=applicant, question_id="cv", expected_bytes=9, actual_bytes=9, scan_status="clean",
        declared_mime="application/pdf", canonical_mime="application/pdf", sha256="a" * 64, object_key="applications/1/a.pdf")
    Makerspace.objects.filter(pk=space.pk).update(archived_by=archiver)

    projection = project_makerspace_source(space.pk, capture_id="capture-kept")

    assert projection.rows["makerspaces.MembershipApplicationFile"] == ()
    named = {item["emitted_user_pk"] for item in (*projection.user_closure.included, *projection.user_closure.stubbed)}
    assert not named & {applicant.pk, archiver.pk}
    assert {row["id"] for row in projection.rows["accounts.User"]} == named
