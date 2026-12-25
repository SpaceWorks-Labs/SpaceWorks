"""Space-written templates run in a restricted engine (decision 2192, B13 F1).

Database-free. No test here renders anything large: each attack is proven by a small input
that must be refused, or by a cap lowered for the test.
"""
import pytest
from django.core.exceptions import ValidationError
from django.template import Context, Template, TemplateSyntaxError

from apps.admin_api.serializers_email_templates import template_problem
from apps.integrations import sandbox_templates as sandbox
from apps.integrations.broadcasts_templates import EVENT_STARTER_TEMPLATES
from apps.integrations.email_templates import render_preview
from apps.integrations.email_templates_registry import iter_entries, validate_email_template_strings
from apps.integrations.email_templates_registry_helpers import bag
from apps.integrations.event_labels import with_event_label
from apps.integrations.models import EmailTemplate
from apps.integrations.sandbox_templates import render_tenant

ENTRIES = list(iter_entries())


def _trusted(source, context, autoescape):
    return Template(source or "").render(Context(context, autoescape=autoescape))


@pytest.mark.parametrize("coordinate,entry", ENTRIES, ids=["/".join(key) for key, _ in ENTRIES])
def test_every_shipped_template_saves_and_renders_the_same_in_the_sandbox(coordinate, entry):
    validate_email_template_strings(*coordinate, entry.default_subject, entry.default_text, entry.default_html)
    context = with_event_label(entry.sample_context)
    for source, autoescape in ((entry.default_subject, False), (entry.default_text, False),
                               (entry.default_html, True)):
        assert render_tenant(source, context, autoescape=autoescape) == _trusted(source, context, autoescape)


@pytest.mark.parametrize("starter", EVENT_STARTER_TEMPLATES, ids=lambda item: item["key"])
def test_every_event_starter_template_renders(starter):
    context = {"name": "Alex", "event_title": "Build night", "event_date": "1 May", "event_location": "Lab",
               "ticket_url": "https://x.test/t", "schedule_url": "https://x.test/s",
               "event_url": "https://x.test/e", "feedback_url": "https://x.test/f", "organization": "Org"}
    for source in (starter["subject"], starter["body"]):
        assert render_tenant(source, context) == _trusted(source, context, False)


def test_every_documented_hardware_placeholder_resolves():
    entry = dict(ENTRIES)[("hardware", "staff", "issued")]
    # "items" is the list to loop over; printed bare it shows no object internals.
    names = [field["name"] for field in entry.fields
             if field["name"] != "items" and not field["name"].startswith("item.")]
    assert "Bag(" not in render_tenant("{{ items }}{{ request.makerspace }}", entry.sample_context)
    for name in names:
        expected = _trusted("{{ " + name + " }}", entry.sample_context, False)
        if name in ("request.return_due_at", "now"):
            expected += " UTC"  # a time a space prints as it is names its zone (2306)
        assert render_tenant("{{ " + name + " }}", entry.sample_context) == expected
    loop = "{% for item in items %}{{ item.product.name }}:{{ item.requested_quantity }}{% endfor %}"
    assert render_tenant(loop, entry.sample_context) == "Cordless Drill:2"


@pytest.mark.parametrize("source,named", [
    ("{% lorem 3 w %}", "lorem"), ("{% load i18n %}", "load"), ('{% include "email/base.html" %}', "include"),
    ('{% extends "email/base.html" %}', "extends"), ('{% extends "other.html" %}{% block body %}{% endblock %}', "extends"),
    ("{% debug %}", "debug"), ("{% widthratio 1 1 9 %}", "widthratio"), ("{% cycle 'a' 'b' %}", "cycle"),
    ('{{ "a"|center:"9" }}', "center"), ('{{ "a"|ljust:"9" }}', "ljust"), ('{{ "a"|rjust:"9" }}', "rjust"),
    ('{{ "a"|add:"a" }}', "add"), ('{{ 1|floatformat:"9" }}', "floatformat"),
    ('{% if "a"|wordwrap:"1" %}{% endif %}', "wordwrap"), ('{% filter upper %}a{% endfilter %}', "filter"),
])
def test_tags_and_filters_outside_the_allow_list_are_refused_by_name(source, named):
    with pytest.raises(TemplateSyntaxError, match=named):
        render_tenant(source, {})
    with pytest.raises(ValidationError, match=named):
        validate_email_template_strings("hardware", "requester", "request_issued", "s", source, "")


def test_a_dotted_name_reads_data_and_never_calls_a_method():
    called = []

    class Service:
        def wipe(self):
            called.append(True)

    context = {"name": "ab", "person": bag(name="Alex", nested={"k": "v"}), "rows": [1], "service": Service()}
    source = "{{ name.encode.hex }}{{ name.upper }}{{ rows.pop }}{{ person.nested.clear }}"
    assert render_tenant(source + "{{ service.wipe }}{{ person }}{{ rows.0 }}{{ person.nested.k }}", context) == "1v"
    assert called == []
    assert context["rows"] == [1]


@pytest.mark.parametrize("source", [
    "{% for a in word %}{% for b in word %}{% for c in word %}{% endfor %}{% endfor %}{% endfor %}",
    "{% for a in word %}{% for b in word %}{% for c in word %}x{% endfor %}{% endfor %}{% endfor %}",
])
def test_nested_loops_stop_while_they_run(source, monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_STEPS", 200)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant(source, {"word": "abcdefghij"})


def test_repeated_output_stops_at_the_cap(monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_OUTPUT_CHARS", 30)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant("{% for a in word %}{{ word }}{% endfor %}", {"word": "abcdefghij"})


@pytest.mark.parametrize("source", [
    "{{ word|upper|lower|upper|lower }}",
    "{% if word|upper|lower|upper|lower %}y{% endif %}",
    "{% if word|upper|lower|upper|lower == 'x' %}y{% endif %}tail",
])
def test_filter_work_is_capped_even_inside_a_condition(source, monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_FILTER_CHARS", 25)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant(source, {"word": "abcdefghij"})


def test_an_oversized_source_and_date_format_are_refused(monkeypatch):
    with pytest.raises(TemplateSyntaxError, match="date format"):
        render_tenant("{{ today|date:long }}", {"today": __import__("datetime").date(2026, 1, 1), "long": "r" * 65})
    monkeypatch.setattr(sandbox, "MAX_SOURCE_CHARS", 10)
    with pytest.raises(TemplateSyntaxError, match="too long"):
        render_tenant("x" * 11, {})


def test_the_shipped_wrapper_is_kept_and_values_stay_escaped():
    source = '{% extends "email/base.html" %}\n{% block body %}<p>{{ name }}</p>{% endblock %}'
    output = render_tenant(source, {"name": "<script>"}, autoescape=True)
    assert "<p>&lt;script&gt;</p>" in output
    assert output == _trusted(source, {"name": "<script>"}, True)


def test_preview_refuses_a_padding_attack():
    with pytest.raises(TemplateSyntaxError, match="lorem"):
        render_preview("hardware", "requester", "request_issued", "s", "{% lorem 3 w %}", "")


@pytest.mark.parametrize("source", [
    '{{ ""' + "|lower" * 30 + " }}",
    '{% if ""' + "|lower" * 30 + " %}y{% endif %}",
])
def test_filters_on_empty_text_are_not_free(source, monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_FILTER_CHARS", 25)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant(source, {})


def test_every_value_looked_up_costs_a_step(monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_STEPS", 200)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant('{% for a in word %}{% firstof' + ' ""' * 30 + " %}{% endfor %}", {"word": "abcdefghij"})


@pytest.mark.parametrize("source,message", [
    ("{{" * 101 + "\n}}", "never closed"),
    ("{% if 1 %}{% endif %}" * 6, "too many tags"),
    ("{{ a" + " " * 40 + "|lower }}", "tag in this template is too long"),
])
def test_sources_that_are_slow_to_split_are_refused(source, message, monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_TAGS", 10)
    monkeypatch.setattr(sandbox, "MAX_TAG_CHARS", 30)
    with pytest.raises(TemplateSyntaxError, match=message):
        render_tenant(source, {})


def test_render_time_is_limited(monkeypatch):
    monkeypatch.setattr(sandbox, "MAX_SECONDS", -1)
    with pytest.raises(TemplateSyntaxError, match="too much"):
        render_tenant("{{ a }}", {"a": "b"})


def test_a_stored_template_that_sending_skips_is_named():
    row = EmailTemplate(stream="hardware", audience="requester", key="request_issued",
                        subject="s", text_body="{% lorem 3 w %}", html_body="")
    assert "lorem" in template_problem(row)
    row.text_body = "Hello"
    assert template_problem(row) == ""
    assert template_problem(None) == ""
