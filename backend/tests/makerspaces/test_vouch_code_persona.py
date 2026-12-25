"""persona-fx-membership F12 (decision 2127): a vouch names an unguessable code, never an application number."""
from apps.makerspaces.models import MembershipRequest
from apps.makerspaces.vouch_codes import ALPHABET, new_vouch_code, normalise_vouch_code


def test_a_code_is_eight_unambiguous_characters_and_a_number_is_not_one():
    code = new_vouch_code()
    assert len(code) == 8 and set(code) <= set(ALPHABET) and not set("01OIL") & set(ALPHABET)
    assert normalise_vouch_code(f" {code[:4].lower()}-{code[4:].lower()} ") == code
    for wrong in ("21", "1000000", "10000001", "", code[:7], code + "A"):
        assert normalise_vouch_code(wrong) == ""


def test_the_model_keeps_codes_unique_per_space():
    names = {item.name for item in MembershipRequest._meta.constraints}
    assert "uniq_membership_request_vouch_code" in names
