"""GAP-MEMBER3B (1150): archive / unarchive / purge `/control/` actions, the REFUSED rows with exact messages.

The allowed rows are `tests/governance/test_gov_lifecycle_admin.py::test_recent_platform_operator_can_archive_unarchive_and_purge_hidden_row`
and the step-up refusal for every lifecycle action is `...::test_lifecycle_selection_and_direct_confirmation_need_recent_proof`.
Here: the wrong-state rows say exactly why, change nothing and write nothing.
"""
import pytest
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.governance.test_gov_lifecycle import platform
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def _post(space, action, **extra):
    client = Client(HTTP_HOST="localhost")
    force_recent_control_login(client, platform())
    data = {"action": action, ACTION_CHECKBOX_NAME: str(space.pk), f"slug_{space.pk}": space.slug, **extra}
    response = client.post(reverse("admin:makerspaces_makerspace_changelist"), data, follow=True)
    return [str(m) for m in response.context["messages"]]


def test_unarchiving_an_active_space_is_refused_with_the_exact_message_and_writes_nothing():
    space = make_space("gm3x-life-unarchive")
    messages = _post(space, "unarchive_makerspaces")
    assert messages == [f"{space.name} ({space.slug}): ['Makerspace is not archived.']"]
    assert not AuditLog.objects.filter(action="makerspace.unarchived").exists()


def test_purging_an_active_space_is_refused_with_the_exact_message_and_the_row_stays():
    space = make_space("gm3x-life-purge")
    messages = _post(space, "purge_makerspaces", confirm_purge="1")
    assert messages == [f"{space.name} ({space.slug}): ['Cannot purge a makerspace that is not archived.']"]
    assert Makerspace.objects.filter(pk=space.pk).exists()
    assert not AuditLog.objects.filter(action__in=["makerspace.purged", "makerspace.purge_started"]).exists()


def test_a_purge_with_the_wrong_typed_slug_is_refused_and_the_row_stays():
    space = make_space("gm3x-life-slug")
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    messages = _post(space, "purge_makerspaces", confirm_purge="1", **{f"slug_{space.pk}": "not-the-slug"})
    assert messages == [f"{space.name} ({space.slug}): slug confirmation did not match"]
    assert Makerspace.objects.filter(pk=space.pk).exists()


def test_archiving_an_already_archived_space_is_refused_and_writes_no_second_audit_row():
    space = make_space("gm3x-life-archive")
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    messages = _post(space, "archive_makerspaces", confirm_archive="1")
    assert len(messages) == 1 and messages[0].startswith(f"{space.name} ({space.slug}): ")
    assert not AuditLog.objects.filter(action="makerspace.archived", makerspace=space).exists()
