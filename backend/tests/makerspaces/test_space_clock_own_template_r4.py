"""A space's own template that prints a time as it is names the zone (decision 2306)."""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace

from apps.integrations.sandbox_templates import render_tenant
from apps.makerspaces.local_time import space_clock
from apps.makerspaces.models import Makerspace

# 12:30 UTC on 20 December is 6 p.m. in Kolkata.
DUE = datetime(2026, 12, 20, 12, 30, tzinfo=dt_timezone.utc)


def _render(source, value=DUE, **options):
    with space_clock(Makerspace(name="Lab", slug="lab", timezone="Asia/Kolkata")):
        return render_tenant(source, {"request": SimpleNamespace(return_due_at=value)}, **options)


def test_a_time_printed_without_a_filter_names_its_zone():
    assert "6 p.m. IST" in _render("Return by: {{ request.return_due_at }}")
    assert "6 p.m. IST" in _render('{% firstof request.return_due_at "none" %}')


def test_a_value_already_on_a_zone_keeps_it():
    ist = dt_timezone(timedelta(hours=5, minutes=30), "IST")
    assert "6 p.m. IST" in _render("{{ request.return_due_at }}", DUE.astimezone(ist), use_tz=False)


def test_a_date_or_time_filter_stays_as_written():
    assert _render('{{ request.return_due_at|date:"H:i" }}') == "18:00"
    assert _render('{% with due=request.return_due_at %}{{ due|time:"H:i" }}{% endwith %}') == "18:00"


def test_a_zone_the_template_prints_itself_is_not_written_twice():
    for zone in ('date:"T"', 'time:"e"'):
        text = _render("Return by: {{ request.return_due_at }} {{ request.return_due_at|%s }}" % zone)
        assert text.count("IST") == 1 and "6 p.m." in text


def test_a_filter_without_a_zone_leaves_the_bare_time_named():
    for filtered in ('date:"H:i"', 'date:"DATETIME_FORMAT"', r'date:"H\\T"'):
        assert "6 p.m. IST" in _render("{{ request.return_due_at }} {{ request.return_due_at|%s }}" % filtered)
