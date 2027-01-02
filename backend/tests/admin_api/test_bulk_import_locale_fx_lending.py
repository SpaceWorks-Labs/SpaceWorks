"""persona-fx-lending F7: German Excel CSV (`;`) is read, and booleans never silently turn an unknown word into False."""
from apps.admin_api.bulk_import_parsers import delimited_rows
from apps.admin_api.bulk_import_rows import _bool_value


def test_semicolon_csv_keeps_its_columns():
    rows = delimited_rows("Name;Öffentlich\nBohrer, groß;ja\n".encode("utf-8"), None)
    assert rows == [{"Name": "Bohrer, groß", "Öffentlich": "ja"}]


def test_comma_and_single_column_csv_still_read():
    assert delimited_rows(b"name,qty\nDrill,3\n", None) == [{"name": "Drill", "qty": "3"}]
    assert delimited_rows(b"name\nDrill\n", None) == [{"name": "Drill"}]


def test_boolean_words_in_english_and_german():
    for word in ("ja", "JA", "x", "wahr", "1", "true", "yes", "y"):
        assert _bool_value(word) is True, word
    for word in ("nein", "falsch", "0", "false", "no", "n", ""):
        assert _bool_value(word) is False, word
    assert _bool_value("vielleicht") is None
