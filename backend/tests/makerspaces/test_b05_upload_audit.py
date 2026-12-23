"""The application file upload is audited once the file exists (backend-B05 F4)."""
import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import application_files as files
from tests.makerspaces.test_application_files_989 import SCHEMA as FILE_SCHEMA
from tests.makerspaces.test_application_files_989 import png, stage, store, world  # noqa: F401 - `store` fixture

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_file_upload_is_audited_when_the_file_exists_not_at_presign(store):  # noqa: F811
    makerspace, _, applicant = world()
    question = files.file_question(FILE_SCHEMA, "doc")
    uploaded = AuditLog.objects.filter(makerspace=makerspace, action="membership.application_file_uploaded")
    question, args = stage(store, applicant, makerspace, png(), question=question)
    assert not uploaded.exists()
    done = files.complete(applicant, makerspace, question, **args)
    assert uploaded.get().target_id == str(done["asset_id"])
