"""B03 r4 F3/F4 (decisions 2254 and 2299): crew is never counted as a registration or against capacity.

Reads the source: every statement that counts event registrations must leave crew out, with
`capacity.takes_place_q` / `capacity.taking_places` or an `is_crew` filter. Database-free.
"""
import ast
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
SUBJECT = ("EventRegistration.objects", ".registrations", '"registrations', "'registrations",
           "__registrations", "eventregistration", "registrations.")
COUNTS = (".count()", "Count(", ".iterator()")
LEAVES_CREW_OUT = ("is_crew", "takes_place_q", "taking_places")
# A person's own record is not a number of guests: crew work counts, as their list shows it (B03 r5 F3).
OWN = "a person's own attendance, listed beside the number"
# (file, function): why crew belong in this count.
CREW_BELONG = {
    ("events/serializers_event_details.py", "get_registration_counts"): "status counts keep every row; crew_counts travels beside them",
    ("events/services_series_update.py", "preview_series"): "who is told about a change, crew included",
    ("makerspaces/reports_community.py", "build_community_engagement"): "native app registrations, not events",
    ("events/certificates/print_boundary.py", "source_admission"): "checks that every chosen row exists",
    ("events/checkin_lists.py", "counts"): "who may collect at a list; crew eat too",
    ("events/member_history.py", "history_for_space"): OWN,
    ("admin_api/member_activity.py", "events"): OWN,
    ("makerspaces/profile_services.py", "profile_activity"): OWN,
    ("makerspaces/member_usage_service.py", "events"): OWN,
}


def _statements(function):
    for node in ast.walk(function):
        if isinstance(node, ast.stmt) and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                ast.If, ast.For, ast.While, ast.With, ast.Try, ast.ClassDef)):
            yield node
        elif isinstance(node, ast.For):
            yield node.iter
        elif isinstance(node, (ast.If, ast.While)):
            yield node.test


def _findings():
    for path in sorted(APPS.rglob("*.py")):
        if "migrations" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        if "egistration" not in source:
            continue
        name = path.relative_to(APPS).as_posix()
        for function in ast.walk(ast.parse(source)):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            safe, rows = set(), set()  # names of queries that leave crew out; names of registration queries
            for node in sorted(_statements(function), key=lambda item: item.lineno):
                text = ast.get_source_segment(source, node) or ""
                used = {item.id for item in ast.walk(node) if isinstance(item, ast.Name)}
                clean = any(marker in text for marker in LEAVES_CREW_OUT) or used & safe
                if clean and isinstance(node, ast.Assign):
                    safe |= {target.id for target in node.targets if isinstance(target, ast.Name)}
                about = any(s in text for s in SUBJECT) or used & rows
                if about and isinstance(node, ast.Assign):
                    rows |= {target.id for target in node.targets if isinstance(target, ast.Name)}
                if not clean and about and any(c in text for c in COUNTS):
                    yield (name, function.name), node.lineno


def test_every_registration_count_leaves_crew_out():
    wrong = [f"{key[0]}:{line} {key[1]}" for key, line in _findings() if key not in CREW_BELONG]
    assert wrong == []


def test_the_reviewed_exceptions_still_exist():
    assert set(CREW_BELONG) <= {key for key, _ in _findings()}
