"""RECOVER-PLATFORM (decision 1217): drive a /control/ list action over HTTP as the three actors that must be refused.

``refused_everywhere`` posts the action as anonymous, a plain member and a Space Manager; the gate answers 302 (control login, or the
re-authentication step for authority models) for the first and exactly 403 for the others, and ``snapshot`` (a callable returning comparable rows)
must not move.
"""
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.reauthentication_control import CONTROL_AUTHORITY_MODELS
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_control_login


def super_client(name="rcp-root"):
    root = User.objects.create_user(username=name, password="Rcp control password 19!", account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    client = Client(HTTP_HOST="localhost")
    force_recent_control_login(client, root)
    return root, client


def post_action(client, model_label, action, pks, **extra):
    app, model = model_label.split(".")
    data = {"action": action, ACTION_CHECKBOX_NAME: [str(pk) for pk in pks], "index": "0", "control_confirmed": "yes", **extra}
    return client.post(reverse(f"admin:{app}_{model}_changelist"), data)


def refused_everywhere(model_label, action, pks, space, snapshot, **extra):
    """Anonymous -> 302 to the control login; member and Space Manager -> 403; nothing changes."""
    before = snapshot()
    member = User.objects.create_user(username=f"rcp-member-{action}", password="x")
    manager = make_staff(space, username=f"rcp-manager-{action}", password="x")
    for who, user in (("anonymous", None), ("member", member), ("manager", manager)):
        client = Client(HTTP_HOST="localhost")
        if user is not None:
            client.force_login(user)
        response = post_action(client, model_label, action, pks, **extra)
        if user is None:
            assert response.status_code == 302, (who, action, response.status_code)
            expected = ("/mfa/reauth/?next=%2Fcontrol%2F" if model_label in CONTROL_AUTHORITY_MODELS
                        else "/control/login/?next=/control/")
            assert response["Location"].startswith(expected), (who, action, response["Location"])
        else:
            assert response.status_code == 403, (who, action, response.status_code)
    assert snapshot() == before, action
