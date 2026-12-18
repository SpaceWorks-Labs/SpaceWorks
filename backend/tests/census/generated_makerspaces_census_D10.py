"""Makerspaces state families (round 4): live choices generate inputs; reviewed policies decide outcomes.

Only a field/writer with a completed real-service runner is enrolled. Every other makerspaces key
keeps its exact source location and a NAMED missing fact (never an exemption), largest module first.
"""
from collections import Counter
from dataclasses import dataclass
from importlib import import_module
from itertools import product

from tests.census.discovery_census_D10 import choices, declared_state_fields, state_writers

HOURS = "test_generated_makerspaces_volunteer_census_D10.py::test_hours_review_from_every_live_state_and_decision"
HOURS_LOG = "test_generated_makerspaces_volunteer_census_D10.py::test_log_hours_pending_or_staff_approved_and_refusals"
CREDIT = "test_generated_makerspaces_volunteer_census_D10.py::test_credit_from_every_live_state_and_command"
CONVERT = "test_generated_makerspaces_volunteer_census_D10.py::test_convert_blocks_remainder_and_void_never_reminted"
SPLIT = "test_generated_makerspaces_volunteer_census_D10.py::test_partial_application_splits_and_stamps"
INVITE = "test_generated_makerspaces_invitations_census_D10.py::test_invitation_request_from_every_live_state_and_command"
SUBMIT = "test_generated_makerspaces_invitations_census_D10.py::test_submit_creates_a_pending_lead_with_audit"
PREFIX = "apps.makerspaces."


@dataclass(frozen=True)
class Family:
    model_path: str
    commands: tuple
    writers: tuple
    proof: str

    @property
    def field_key(self):
        return self.model_path + ".status"

    @property
    def model(self):
        module, name = self.model_path.rsplit(".", 1)
        return getattr(import_module(module), name)


FAMILIES = (
    Family(PREFIX + "models_volunteer.VolunteerHourEntry", ("approve", "reject"),
           (PREFIX + "volunteer_hours.review_entry",), HOURS),
    Family(PREFIX + "models_volunteer.VolunteerCredit", ("void", "reduce"),
           (PREFIX + "volunteer_credit.void_credit", PREFIX + "volunteer_credit.stamp_applied"), CREDIT),
    Family(PREFIX + "models_invitation_requests.InvitationRequest", ("invite", "decline"),
           (PREFIX + "invitation_request_services.invite_from_request",
            PREFIX + "invitation_request_services.decline_request"), INVITE),
)
# Writers whose proof is not the family's command matrix (constructors / minting / splitting).
EXTRA_WRITERS = {
    PREFIX + "volunteer_hours.log_hours": HOURS_LOG,
    PREFIX + "volunteer_credit.convert_available_minutes": CONVERT,
    PREFIX + "volunteer_credit._split": SPLIT,
    PREFIX + "invitation_request_services.submit_invitation_request": SUBMIT,
}
# Missing facts for the modules read in round 4 and judged not yet constructible without a
# notification/authority/anonymisation oracle. Anything else gets the generic fact.
FACTS = {
    "membership_erasure": "approve/reject send notify_erasure_decision and approve runs _revoke_locked + "
                          "anonymise: the notice envelope audits and the blanked-row projection are required",
    "membership_revocation": "ends terms, cards, sessions and refunds due (#68): the cross-model effect and "
                             "refund-due oracle is required",
    "guest_pass_lifecycle": "pass lifecycle needs the pass-kind/valid-window policy and QR/entry side effects",
    "membership_admission": "admission transitions need the join-mode/plan/fee/application-form policy matrix "
                            "and activation effects",
}


def parameters(family):
    # Iterate the LIVE choices, never the policy's keys, so a new choice cannot vanish.
    return tuple(product(choices(family.model, "status"), family.commands))


def field_cases():
    return {family.field_key: family.proof for family in FAMILIES}


def writer_cases():
    result = {key: family.proof for family in FAMILIES for key in family.writers}
    result.update(EXTRA_WRITERS)
    return result


def _fact(path, line, subject):
    module = path.rsplit("/", 1)[-1].removesuffix(".py").removeprefix("models_")
    for token, fact in FACTS.items():
        if module.startswith(token) or token in module:
            return f"{path}:{line}: {subject}; {fact}"
    return f"{path}:{line}: {subject}; persistent receiver and complete allowed/refused/effect/audit/replay policy required"


def remaining(excluded_fields=(), excluded_writers=()):
    fields = {field.key: _fact(field.path, field.line, "owning-service state constructor/command matrix")
              for field in declared_state_fields() if field.key.startswith(PREFIX)}
    writers = {writer.key: _fact(writer.path, writer.line, "writer " + "/".join(writer.fields))
               for writer in state_writers() if writer.key.startswith(PREFIX)}
    result = {}
    for label, found, enrolled, excluded in (
            ("fields", fields, field_cases(), excluded_fields),
            ("writers", writers, writer_cases(), excluded_writers)):
        missing = set(found) - set(enrolled) - set(excluded)
        sizes = Counter(key.split(".")[2] for key in missing)
        result[label] = {key: found[key] for key in sorted(missing, key=lambda key: (-sizes[key.split(".")[2]], key))}
        assert set(result[label]) == missing
    return result
