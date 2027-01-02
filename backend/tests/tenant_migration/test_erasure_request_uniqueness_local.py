"""How the two one-open-request rules of an erasure request behave in a space move."""
from apps.makerspaces.models_membership_privacy import MembershipErasureRequest
from apps.tenant_migration.models_import_job import ImportIdentityDecision
from apps.tenant_migration.projection_guards import discover_unique_constraint_risks, validate_projection_registry

LABEL = "makerspaces.MembershipErasureRequest"


def _constraint(model, name):
    return next(item for item in model._meta.constraints if item.name == name)


def test_the_move_registries_match_the_models():
    validate_projection_registry()


def test_the_rule_for_a_person_without_a_membership_is_scoped_to_its_space():
    risks = {risk.constraint_name for risk in discover_unique_constraint_risks() if risk.model_label == LABEL}
    assert risks == {"uniq_membership_open_erasure"}
    assert _constraint(MembershipErasureRequest, "uniq_guest_open_erasure").fields == ("makerspace", "holder")


def test_two_people_of_one_import_never_become_one_account():
    assert _constraint(ImportIdentityDecision, "uniq_import_job_target_user").fields == ("job", "target_user")
