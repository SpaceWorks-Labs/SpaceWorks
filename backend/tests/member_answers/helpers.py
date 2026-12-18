"""Shared fixtures for the durable member answers (join package, decisions 7 and 10)."""
import json

from django.urls import reverse

from apps.makerspaces.membership_admission_settings import update_settings
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

WHY = {"id": "why", "label": "Why join?", "type": "paragraph", "required": True, "options": []}
CRAFT = {"id": "craft", "label": "Craft", "type": "short_text", "required": True, "options": []}
V2 = {
    "schema_version": 2, "form_id": "join", "revision": 1,
    "questions": [
        {"id": "craft", "type": "short_text", "label": "Craft", "required": True},
        {"id": "level", "type": "single_choice", "label": "Level", "required": False,
         "options": [{"id": "novice", "label": "Novice"}, {"id": "pro", "label": "Pro"}]},
        {"id": "pro_note", "type": "short_text", "label": "Pro details", "required": True,
         "show_if": {"field_id": "level", "op": "eq", "value": "pro"}},
    ],
}


def make_world(slug, schema=None):
    """A space with every live switch on, a manager, a join form and one member without any answers."""
    space = live_space(slug, MODULE_KEYS)
    manager = make_staff(space, username=f"{slug}-manager")
    set_form(space, manager, schema if schema is not None else [WHY])
    user = make_member(space, username=f"{slug}-member")
    return space, manager, user, MakerspaceMembership.objects.get(makerspace=space, user=user)


def set_form(space, manager, schema):
    update_settings(manager, space, {"join_mode": "approval", "application_schema": schema})


def add_member(space, name):
    user = make_member(space, username=name)
    return user, MakerspaceMembership.objects.get(makerspace=space, user=user)


def admit_with_snapshot(space, user, answers):
    """An active, admission-managed request carrying `answers` ({id: (type, value)}) as its private snapshot."""
    snapshot = {"answers": [{"id": key, "label": key, "type": kind, "value": value}
                            for key, (kind, value) in answers.items()]}
    return MembershipRequest.objects.create(
        makerspace=space, user=user, kind="request", state="active", requested_by=user, admission_managed=True,
        application_answers=json.dumps(snapshot))


def details_url(space):
    return reverse("member-details", kwargs={"makerspace_id": space.pk})


def drop_feature(space, *keys):
    space.enabled_features = [f for f in space.enabled_features if f not in keys]
    space.save()
