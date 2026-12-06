"""D02 round 10 family F (1/2): credentials (badges, seeds, library capture), admission staff routes, review stages.

Same contract as the other lanes: ``HOOKS`` prepare state through the real writers, ``VALUES`` supply the body facts only
that state knows. Every builder guards on the exact mounted path because a prefix also reaches sibling routes.
"""
import base64
import json
from pathlib import Path
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import envelope

ADMIN = "/api/v1/admin/events/<int:pk>/"
FIXTURES = Path(__file__).resolve().parents[2] / "events" / "programme" / "contracts" / "fixtures" / "template-seed-v2.json"
RESTORE = ADMIN + "teams/<int:team_id>/restore/"
DESIGN = ADMIN + "badges/designs/"
PRINT = ADMIN + "badges/print-jobs/"
SEED = ADMIN + "design-seeds/install/"
CAPTURE = "/api/v1/admin/makerspaces/<int:makerspace_id>/event-certificate-library/from-event/"
RSVP = ADMIN + "applications/<int:application_id>/rsvp-on-behalf/"
PANEL = ADMIN + "application-stages/<int:stage_id>/panel/"
APPLY = ADMIN + "application-stages/<int:stage_id>/assignment-apply/"
STOCK = "cr80-landscape"


def _event(world):
    event = world.objects["event"]
    event.refresh_from_db()
    return event


def _fixture(name):
    return json.loads(FIXTURES.read_text(encoding="utf-8"))[name]


def credential_keys():
    """Deployment keys for the registration credential (issued by RSVP accept and badge printing)."""
    from django.conf import settings
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"f" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"g" * 32).decode()


# ---- teams ----------------------------------------------------------------------------------------
def restore_world(world, operation, actor):
    """A second team, led by a peer, deleted by staff inside the undo window.

    The shared programme seed re-creates the actor's own team when its membership is gone, under the SAME normalised name,
    which made every restore refuse team_name_taken; deleting a different team keeps the actor's team intact."""
    if operation.path != RESTORE or "d02f_restore_team" in world.objects:
        return
    from apps.events.hackathons import team_moderation, team_workflow
    from tests.census.adapters.d02_team_world import _confirmed_peer
    event = _event(world)
    team = team_workflow.create(event_id=event.pk, actor=_confirmed_peer(world, "restore"),
                                data=envelope(name="D02 restore team"))
    team_moderation.delete(event_id=event.pk, team_id=team.pk, actor=world.actor, data=envelope(team.version))
    world.objects["d02f_restore_team"] = team

    def supplier():
        team.refresh_from_db()
        return team.version
    world.objects["d02_expected_version"] = supplier


# ---- credentials ----------------------------------------------------------------------------------
def _design_values(world, operation, serializer, bindings):
    if operation.path != DESIGN:
        return {}
    seed = _fixture("badge_seed")
    return {"document": seed["document"], "stock": seed["stock"], "expected_version": _event(world).version}


def _seed_values(world, operation, serializer, bindings):
    from apps.events.certificates.seeds import catalogue
    row = catalogue(kind="badge", theme="light", stock=STOCK)[0]
    return {"kind": "badge", "theme": "light", "stock": STOCK, "seed_id": row["seed_id"],
            "seed_version": row["seed_version"], "expected_version": _event(world).version}


def print_world(world, operation, actor):
    """A saved badge design for the event (the real design writer) and the keys a printed QR needs."""
    if operation.path != PRINT or operation.method != "POST":
        return
    credential_keys()
    if "d02f_design" not in world.objects:
        from apps.events.certificates.badge_designs import save_design
        seed = _fixture("badge_seed")
        world.objects["d02f_design"] = save_design(
            _event(world).pk, actor=actor, document=seed["document"], stock=seed["stock"], operation_id=uuid4(),
            expected_version=_event(world).version)


def _print_values(world, operation, serializer, bindings):
    if operation.path != PRINT or operation.method != "POST":
        return {}
    return {"registration_ids": [world.objects["registration"].pk], "template_revision": world.objects["d02f_design"].pk,
            "stock": STOCK, "include_photo": False, "expected_version": _event(world).version}


def capture_world(world, operation, actor):
    """An event-owned certificate design revision the library capture freezes (the real template writer)."""
    if "d02f_revision" in world.objects:
        return
    from apps.events.services_certificate_templates import save_template
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk):
        world.objects["d02f_revision"] = save_template(_event(world), actor=actor, parameters=_fixture("seed")["document"])


def _capture_values(world, operation, serializer, bindings):
    return {"event_id": _event(world).pk, "revision_id": world.objects["d02f_revision"].pk,
            "name": "D02 captured design", "expected_version": 0, "template_id": None}


# ---- admission and review stages ------------------------------------------------------------------
def rsvp_world(world, operation, actor):
    """Accepting on behalf issues the applicant's registration credential, which needs the deployment keys."""
    credential_keys()


def stage_world(world, operation, actor):
    """A review stage the real stage writer made, with the actor on its panel for the assignment route."""
    if operation.path not in {PANEL, APPLY}:
        return
    from apps.events.hackathons import admission_stages
    event = _event(world)
    if "d02f_review_stage" not in world.objects:
        world.objects["d02f_review_stage"] = admission_stages.create(
            event_id=event.pk, actor=actor, data=envelope(name="D02 review stage", reviews_per_application=1))
    stage = world.objects["d02f_review_stage"]
    stage.refresh_from_db()
    if operation.path == APPLY and not stage.panel.filter(removed_at__isnull=True).exists():
        admission_stages.set_panel(event_id=event.pk, stage_id=stage.pk, actor=actor,
                                   data=envelope(stage.version, reviewer_ids=[actor.pk]))


def _stage_values(world, operation, serializer, bindings):
    stage = world.objects["d02f_review_stage"]
    stage.refresh_from_db()
    if operation.path == PANEL:
        return {"reviewer_ids": [world.actor.pk], "expected_version": stage.version}
    from apps.events.hackathons import admission_stage_assign
    plan = admission_stage_assign.preview(event=_event(world), stage=stage, seed="d02-seed", strategy="balanced")
    return {"seed": "d02-seed", "strategy": "balanced", "fingerprint": plan["fingerprint"],
            "expected_version": stage.version}


HOOKS = {RESTORE: restore_world, PRINT: print_world, CAPTURE: capture_world, RSVP: rsvp_world,
         PANEL: stage_world, APPLY: stage_world}
VALUES = {DESIGN: _design_values, SEED: _seed_values, PRINT: _print_values, CAPTURE: _capture_values,
          PANEL: _stage_values, APPLY: _stage_values}
