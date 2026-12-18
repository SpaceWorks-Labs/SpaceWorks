"""Event state families: live choices generate inputs; reviewed policies decide outcomes.

Only completed constructors/runners enroll a field or writer. The other event
families retain every exact key and its missing fact, ordered largest first.
"""
from collections import Counter
from dataclasses import dataclass
from importlib import import_module
from itertools import product

from tests.census.discovery_census_D10 import choices, declared_state_fields, state_writers


@dataclass(frozen=True)
class Family:
    model_path: str
    states: tuple
    commands: tuple
    writers: tuple
    proof: str

    @property
    def field_key(self):
        return self.model_path + ".state"

    @property
    def model(self):
        module, name = self.model_path.rsplit(".", 1)
        return getattr(import_module(module), name)


FAMILIES = (
    Family("apps.events.hackathons.admission_stage_models.AdmissionStage",
           ("draft", "open", "closed"), ("draft", "open", "closed", "__invalid__"),
           ("apps.events.hackathons.admission_stages.create",
            "apps.events.hackathons.admission_stages.update"),
           "test_generated_event_rounds_census_D10.py::test_admission_stage_from_every_live_pair"),
    Family("apps.events.mentoring.models_rounds.MentorRound",
           ("draft", "live", "closed", "skipped"), ("open", "close", "skip", "__invalid__"), (),
           "test_generated_event_rounds_census_D10.py::test_mentor_round_from_every_live_state_and_command"),
    Family("apps.events.contributions.models_crew.EventCrewMember",
           ("applied", "approved", "declined", "withdrawn", "removed"),
           ("approve", "decline", "withdraw", "remove", "update"),
           ("apps.events.contributions.crew_workflow._approve_locked",
            "apps.events.contributions.crew_workflow.decide",
            "apps.events.contributions.crew_workflow.end"),
           "test_generated_event_crew_census_D10.py::test_crew_command_from_every_live_state"),
)
CREATION_PROOF = "test_generated_event_crew_census_D10.py::test_crew_creation_and_duplicate_from_every_live_state"


def parameters(family):
    # Never remove a newly introduced choice by iterating the policy's keys.
    return tuple(product(choices(family.model, "state"), family.commands))


def field_cases():
    return {family.field_key: family.proof for family in FAMILIES}


def writer_cases():
    result = {key: family.proof for family in FAMILIES for key in family.writers}
    # Constructors have their own whole incoming-state matrix, including rejoin.
    result.update({"apps.events.contributions.crew_workflow." + name: CREATION_PROOF
                   for name in ("signup", "add")})
    return result


def remaining(excluded_fields=(), excluded_writers=()):
    """A constructor is a required fact, never an excuse for an uncovered family."""
    fields = {field.key: f"{field.path}:{field.line}: complete owning-service state constructor/"
              "command/effect/audit/replay policy required"
              for field in declared_state_fields() if field.key.startswith("apps.events.")}
    writers = {writer.key: f"{writer.path}:{writer.line}: persistent receiver and complete "
               "allowed/refused/effect/audit/replay policy required"
               for writer in state_writers() if writer.key.startswith("apps.events.")}
    result = {}
    for label, found, enrolled, excluded in (
            ("fields", fields, field_cases(), excluded_fields),
            ("writers", writers, writer_cases(), excluded_writers)):
        missing = set(found) - set(enrolled) - set(excluded)
        sizes = Counter(".".join(key.split(".")[1:3]) for key in missing)
        result[label] = {key: found[key] for key in sorted(missing, key=lambda key: (
            -sizes[".".join(key.split(".")[1:3])], key))}
        assert set(result[label]) == missing
    return result
