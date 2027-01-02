"""backend-B24-r3 F7: archiving closes a waiting document mail through the real `decide()`, not a stand-in."""
from unittest.mock import patch

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_document_email import DocumentEmailIntent
from apps.integrations.notification_tasks import deliver_envelope, sweep_notification_outbox
from tests.r2_superadmin_local.helpers import control, superadmin

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("archive", [True, False])
def test_a_waiting_document_is_not_mailed_after_the_space_returns(document, document_mail, lane, settings, mailoutbox,
                                                                  archive):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    envelope = document_mail.route("envelope")
    NotificationEnvelope.objects.filter(pk=envelope.pk).update(processed_at=None)
    assert DocumentEmailIntent.objects.get(document=document).state == "initial_pending"
    if archive:
        root = superadmin("b24-document-root")
        assert control(root, lane.space, "archive", {}).status_code == 200
        envelope.refresh_from_db()
        assert envelope.processed_at is not None
        assert DocumentEmailIntent.objects.get(document=document).state == "skipped_permanent"
        assert control(root, lane.space, "unarchive", {}).status_code == 200
    with patch("apps.integrations.notification_tasks.deliver_envelope.delay", side_effect=deliver_envelope.run):
        sweep_notification_outbox()
    # Without the archive the same steps do send it: exactly one mail carries the document. The sweep also
    # sends the payment's own text notice, which has no attachment; after an archive nothing at all goes out.
    assert len([mail for mail in mailoutbox if mail.attachments]) == (0 if archive else 1)
    assert not (archive and mailoutbox)
