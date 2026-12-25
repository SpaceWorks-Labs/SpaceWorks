"""The template preview runs on the clock the mail uses, and the device sample has real times."""
from apps.integrations.email_templates import render_preview
from apps.integrations.email_templates_registry import get_entry
from apps.makerspaces.models import Makerspace


def _preview(stream, audience, key, makerspace=None):
    entry = get_entry(stream, audience, key)
    return render_preview(stream, audience, key, str(entry.default_subject), str(entry.default_text), "",
                          makerspace=makerspace)["text_body"]


def _space():
    return Makerspace(name="Lab", slug="lab", timezone="Asia/Kolkata")


def test_the_device_preview_shows_the_times_with_a_zone():
    text = _preview("devices", "staff", "offline")
    assert "Oct. 10, 2026" in text and "UTC" in text


def test_the_preview_is_on_the_spaces_clock():
    assert "IST" in _preview("devices", "staff", "offline", _space())
    loan = _preview("hardware", "requester", "request_issued", _space())
    assert "11:30 p.m." in loan and "IST" in loan and "UTC" not in loan


def test_the_staff_sample_is_the_same_moment_as_the_rest():
    text = render_preview("hardware", "staff", "issued", "s", "{{ staff_summary }}", "",
                          makerspace=_space())["text_body"]
    assert "11:30 p.m. IST" in text
