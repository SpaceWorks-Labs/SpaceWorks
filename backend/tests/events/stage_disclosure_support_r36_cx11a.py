"""Real immutable form revisions for withdrawn-disclosure regressions."""
from copy import deepcopy

from apps.accounts import rbac
from apps.events.programme.form_models import EventFormRevision
from apps.events.staged_forms.stage_workflow import activate_locked
from apps.events.staged_forms.trigger_service import resolve_participant
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.makerspaces.models import MakerspaceMembership, MembershipAdditionalRole
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.accounts.account_factories import make_staff
from tests.events.staged_forms.conftest import definition
from tests.events.staged_forms.test_inline_submission import outer
from tests.events.staged_forms.test_uploads import create_file


def question(world, policy, *, historical=False):
    row = definition(world.env, key="r36-disclosure-file", questions=[{
        "id": "file", "type": "file", "label": "File", "required": True,
        "sensitive": policy == "finance", "disclosure": {"organizer": not historical and policy != "finance", "reviewer": False, "judge": False},
        "file": {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 10485760}}])
    with outer(world.env) as (event, locks):
        assignment = activate_locked(definition=row,
            subject=resolve_participant(event=event, owner_id=world.owner.pk), locks=locks)
    created = create_file(world.env, row, assignment)
    world.row, world.assignment, world.response = row, assignment, assignment.response
    world.asset = StageFormAsset.objects.get(pk=created["asset_id"])
    world.signed.clear()


def current_schema(world, withdrawal):
    old = world.row.current_revision
    schema = deepcopy(old.schema)
    schema["revision"] = old.revision + 1
    if withdrawal == "removed":
        schema["questions"] = []
    else:
        if not schema["questions"]:
            # Restoring after a removal: take the question back from the submitted revision.
            schema["questions"] = deepcopy(world.response.form_revision.schema["questions"])
        question = schema["questions"][0]
        question["disclosure"]["organizer"] = withdrawal == "historical" and not question.get("sensitive")
    revision = EventFormRevision.objects.create(event=world.event, form_key="stage", selector_kind="stage",
        selector_id=world.row.pk, revision=old.revision + 1, schema=schema)
    world.row.current_revision = revision
    world.row.save(update_fields=["current_revision"])


def actor_for(world, policy):
    if policy == "both":
        return make_staff(world.space, username="r36-both")
    actor = make_staff(world.space, username="r36-" + policy,
        role_slug="event_manager" if policy == "organizer" else "inventory_manager")
    if policy == "organizer":
        membership = MakerspaceMembership.staff_tracks.get(user=actor, makerspace=world.space)
        MembershipAdditionalRole.objects.create(membership=membership, role=world.space.roles.get(slug="inventory_manager"))
    else:
        organization = Organization.objects.create(name="R36 finance", slug="r36-finance")
        OrganizationMakerspace.objects.create(organization=organization, makerspace=world.space, relationship="affiliate")
        OrganizationMembership.objects.create(organization=organization, user=actor, granted_actions=[rbac.Action.VIEW_FINANCE])
    return actor


def expected(policy):
    return {"organizer": (403, "finance_required"), "finance": (403, "permission_denied"), "both": (404, "not_found")}[policy]
