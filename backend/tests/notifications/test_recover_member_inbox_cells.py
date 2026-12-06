"""RECOVER-MEMBER (decision 1217): inbox read / snooze / archive / restore per row state, role and tenancy.

The four row routes are written out as literal path templates so the citation check can match them. The decided
contract (decision 1139): each action is the person's own state on their own row; reading never un-hides, snoozing
keeps an archived row archived, archiving always archives, restoring clears both hides.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.notifications.models_inbox import NotificationInboxRow
from tests.fixed_roles.helpers import staff_account
from tests.notifications.test_flow_member_inbox_states import _put_in_state, _world
from tests.notifications.test_inbox_conditions_246 import _row

pytestmark = pytest.mark.django_db

ROUTES = {
    "read": "/api/v1/notifications/inbox/{space}/{row}/read",
    "snooze": "/api/v1/notifications/inbox/{space}/{row}/snooze",
    "archive": "/api/v1/notifications/inbox/{space}/{row}/archive",
    "restore": "/api/v1/notifications/inbox/{space}/{row}/restore",
}
MISSING = 2_147_000_000


def _body(op):
    return {"until": (timezone.now() + timedelta(days=5)).isoformat()} if op == "snooze" else None


def _post(client, op, space, row_pk):
    return client.post(ROUTES[op].format(space=space.pk, row=row_pk), _body(op), format="json")


@pytest.mark.parametrize("op", ["read", "snooze", "archive", "restore"])
@pytest.mark.parametrize("state", ["visible", "snoozed", "archived"])
def test_each_inbox_action_from_each_row_state_answers_200_and_lands_in_the_decided_state(state, op):
    space, me, client = _world(f"rm-inbox-{op}-{state}")
    row = _row(space, me)
    _put_in_state(row, state)
    done = _post(client, op, space, row.pk)
    assert done.status_code == 200, done.data
    row.refresh_from_db()
    if op == "read":
        assert row.read_at is not None
        assert (row.snoozed_until is not None) == (state == "snoozed") and (row.archived_on is not None) == (state == "archived")
    elif op == "snooze":
        assert row.snoozed_until is not None and (row.archived_on is not None) == (state == "archived")
    elif op == "archive":
        assert row.archived_on is not None
    else:
        assert row.archived_on is None and row.snoozed_until is None


@pytest.mark.parametrize("op", ["read", "snooze", "archive", "restore"])
def test_inbox_actions_refuse_anonymous_401_and_hide_a_foreign_row_and_space_as_the_missing_404(op):
    space, me, client = _world(f"rm-inbox-roles-{op}")
    other = staff_account(space, f"rm-inbox-other-{op}", "space_manager")
    theirs, mine = _row(space, other, "theirs"), _row(space, me, "mine")
    assert _post(APIClient(), op, space, theirs.pk).status_code == 401
    refused = _post(client, op, space, theirs.pk)  # a peer's row in my own space
    missing = _post(client, op, space, MISSING)
    assert refused.status_code == missing.status_code == 404 and refused.json() == missing.json()
    elsewhere, _me2, away = _world(f"rm-inbox-elsewhere-{op}")
    foreign_space = _post(away, op, space, mine.pk)  # my row through a space I do not belong to
    assert foreign_space.status_code == 404
    untouched = NotificationInboxRow.objects.get(pk=theirs.pk)
    assert untouched.read_at is None and untouched.archived_on is None and untouched.snoozed_until is None
    assert NotificationInboxRow.objects.get(pk=mine.pk).read_at is None
    assert _post(client, op, space, mine.pk).status_code == 200  # home control: my own row is not 404
