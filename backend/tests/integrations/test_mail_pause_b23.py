"""The two-minute pause on "send again", and what the pay-link mail says (backend-B23 r4). No database."""

from concurrent.futures import ThreadPoolExecutor

from django.core.cache import cache

from apps.integrations.mail_outcome import send_once

SENT = {"sent": True, "reason": ""}


def test_requests_arriving_together_send_one_mail():
    cache.clear()
    calls = []
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: send_once("shop-receipt:1", "a@example.test",
                                                    lambda: calls.append(1) or SENT), range(8)))
    assert len(calls) == 1
    assert [row["reason"] for row in results].count("already_sent") == 7
    assert all(row["sent_at"] for row in results if not row["sent"])


def test_another_address_or_subject_is_not_held_back_and_a_failure_frees_the_claim():
    cache.clear()
    failed = {"sent": False, "reason": "failed"}
    assert send_once("shop-receipt:1", "a@example.test", lambda: failed) == failed
    assert send_once("shop-receipt:1", "a@example.test", lambda: SENT) == SENT
    assert send_once("shop-receipt:1", "A@example.test", lambda: SENT)["reason"] == "already_sent"
    assert send_once("shop-receipt:1", "b@example.test", lambda: SENT) == SENT
    assert send_once("shop-receipt:2", "a@example.test", lambda: SENT) == SENT


def test_a_send_that_raises_says_nothing_went_and_frees_the_claim():
    cache.clear()

    def broken():
        raise RuntimeError("database is read only")

    assert send_once("shop-receipt:3", "a@example.test", broken) == {"sent": False, "reason": "failed"}
    assert send_once("shop-receipt:3", "a@example.test", lambda: SENT) == SENT
