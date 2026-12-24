"""backend-B15-r3 F4 and L2: rows the database or the member record form would refuse are skipped with a reason."""
from apps.admin_api.bulk_import_members import normalise

MAPPING = {"email": "Email", "state_code": "State", "gstin": "GSTIN", "name": "Name"}


def _row(**cells):
    return normalise({"Email": "a@example.test", **cells}, MAPPING)


def test_a_gstin_of_another_state_is_refused_and_a_spaced_one_is_accepted():
    assert _row(State="32", GSTIN="29ABCDE1234F1Z5")[1] == ["gstin_invalid"]
    data, errors = _row(State="29", GSTIN="29 ABCDE 1234F 1Z5")
    assert (errors, data["gstin"]) == ([], "29ABCDE1234F1Z5")


def test_an_over_long_email_and_a_nul_character_are_reasons_not_server_errors():
    assert "email_invalid" in _row(Email=f"{'a' * 60}@{'b' * 63}.{'c' * 63}.{'d' * 63}.{'e' * 20}.test")[1]
    data, errors = _row(Name="As\x00ha")
    assert "text_invalid" in errors and "\x00" not in data["name"]
