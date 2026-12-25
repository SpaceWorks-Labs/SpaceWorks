"""backend-B09-r9: the audit mask finds addresses and phone numbers inside text, and leaves ids alone."""
import time

import pytest

from apps.audit.services import _sanitize_meta


@pytest.mark.parametrize("text,secret", [
    ("email:someone@example.test", "someone@example.test"),
    ("Banned after mail from Some.One+x@mail.example.co.in, twice", "Some.One+x@mail.example.co.in"),
    ("to=a@b.test;cc=c@d.test", "a@b.test"),
    ("call +91 98765-43210 tomorrow", "98765-43210"),
    ("+1 (415) 555-0132", "555-0132"),
])
def test_an_address_or_number_inside_text_is_fingerprinted(text, secret):
    for meta in ({"note": text}, {"kept": [text]}, {"nested": {"reason": text}}):
        stored = str(_sanitize_meta(meta))
        assert secret not in stored and "hmac-sha256:" in stored


def test_the_same_address_fingerprints_alike_in_and_out_of_text():
    alone = _sanitize_meta({"email": "a@b.test"})["email"]
    assert _sanitize_meta({"note": "a@b.test wrote"})["note"] == f"{alone} wrote"


def test_a_number_under_a_phone_key_needs_no_plus():
    assert _sanitize_meta({"guardian_phone": "98765 43210"})["guardian_phone"].startswith("hmac-sha256:")


@pytest.mark.parametrize("text", [
    "2026-12-25T21:45:00+05:30", "order 12345678901234", "pkg@1.2.3", "@handle", "+12.50 adjustment",
    "3f2b8c1a-1111-2222-3333-444455556666", "UTC+0530",
])
def test_ids_dates_and_amounts_are_left_alone(text):
    assert _sanitize_meta({"reference": text}) == {"reference": text}


@pytest.mark.parametrize("text", [
    "a" * 200_000, "a@" + "a." * 100_000 + "1", "a" * 100_000 + "@" + "a" * 100_000, "a@" * 100_000,
    "@" + "a." * 100_000, "+" * 200_000, "+1" * 100_000, "+1 ( " * 40_000, " +1" * 66_000,
], ids=range(9))
def test_long_text_of_the_worst_kind_is_masked_quickly(text):
    started = time.perf_counter()
    _sanitize_meta({"note": text})
    assert time.perf_counter() - started < 1
