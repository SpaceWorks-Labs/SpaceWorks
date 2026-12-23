"""B02 F5: the moved-event loan subject reads as a sentence."""
from types import SimpleNamespace

from apps.events import linked_change_notices as notices


def test_loan_notice_subject_is_a_whole_sentence(monkeypatch):
    sent = []
    monkeypatch.setattr(notices, "loan_fanout", lambda **kwargs: sent.append(kwargs) or 1)
    monkeypatch.setattr(notices, "body", lambda subject, text, link: (subject, text))
    monkeypatch.setattr(notices, "local_link", lambda *args: "link")
    monkeypatch.setattr(notices, "_revision", lambda *args: "r")
    row = SimpleNamespace(pk=1, request=SimpleNamespace(pk=5, requester=object()))
    notices._loan_notice.__wrapped__(row, SimpleNamespace(pk=2, makerspace=object()), "moved")  # past the savepoint
    assert sent[0]["subject"] is row
    subject, text = sent[0]["own"]
    assert subject == "The event for your loan #5 was rescheduled"
    assert text.startswith("The event your loan #5 is linked to was rescheduled.")
