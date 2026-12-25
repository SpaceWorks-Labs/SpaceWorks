"""Guard: product code does not write a time into words without the clock it is on.

Mails, notices and papers use ``makerspaces.local_time.clock_text`` (or name ``%Z``). The lists below
are the places that write for a machine, a log or a date-only field; add one only with its reason."""
import ast
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
WORDS = {"gettext", "ngettext", "_", "gettext_lazy"}

CLOCK_WITHOUT_ZONE = {
    # logs, admin columns, cron and command output
    "accounts/channel_usage.py", "apiclients/telemetry.py", "audit/models.py", "encryption/admin_keys.py",
    "maintenance/models.py", "operations/models_scheduling.py", "operations/management/commands/run_scheduled_tasks.py",
    # wire formats: signatures, calendar links, form values, series keys
    "audit/canonical.py", "card_designs/wallet/apple.py", "events/services_clone.py", "events/services_recurrence.py",
    "makerspaces/calendar_invites.py", "makerspaces/confirmation_render.py", "notifications/serializers_notices.py",
    "presence/anthias_sync.py",
    # a zone name is written by the same sentence
    "backup/space_restore_notifications.py", "events/share_cards.py", "events/views_embed.py",
    # fields an organiser places on their own badge or ticket, read at the venue
    "events/badge_live_fields.py", "events/id_cards_tickets.py", "events/services_badges.py",
}
ISO_IN_WORDS = {  # date-only values
    "maintenance/reminders.py", "maintenance/reminders_subjects.py", "makerspaces/notifications_p2_members_join.py",
    "payments/donations/notices.py",
}
BARE_FOR_A_MACHINE = {"accounts/account_restore.py"}  # an HMAC input
LOCAL_ISO_FOR_A_MACHINE = set()
STORED_MOMENT_AS_IS = {"events/certificates/merge.py"}  # rows frozen before issue_date keep their bytes


def _is_words(node):
    return isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in WORDS


# `{{ name_at }}` with no filter: the value is text already, written by clock_text.
TEXT_ALREADY = {"subject.expires_at"}
BARE_IN_TEMPLATE = re.compile(r"\{\{\s*([\w.]+(?:_at|_since|_by))\s*\}\}")


def _faults(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if set(BARE_IN_TEMPLATE.findall(node.value)) - TEXT_ALREADY:
            yield "template"
    if (isinstance(node, ast.FormattedValue) and node.format_spec is None
            and isinstance(node.value, ast.Attribute) and node.value.attr.endswith("_at")):
        yield "bare"
    if (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "isoformat"
            and isinstance(node.func.value, ast.Call)
            and getattr(node.func.value.func, "id", getattr(node.func.value.func, "attr", ""))
            in {"to_local", "localtime"}):
        yield "local-iso"
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "strftime":
        pattern = ast.unparse(node.args[0]) if node.args else ""
        if "%H" in pattern and not re.search("%[Zz]", pattern):
            yield "clock"
        if isinstance(node.func.value, ast.Attribute) and node.func.value.attr.endswith("_at"):
            yield "stored"
    if isinstance(node, ast.FormattedValue) and node.format_spec is not None:
        pattern = ast.unparse(node.format_spec)
        if "%H" in pattern and not re.search("%[Zz]", pattern):
            yield "clock"
    if isinstance(node, ast.Constant) and node.value == "DATETIME_FORMAT":
        yield "format"
    filled = None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and _is_words(node.left):
        filled = node.right
    if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "format" and _is_words(node.func.value):
        filled = node
    if filled is not None and any(isinstance(child, ast.Call) and getattr(child.func, "attr", "") == "isoformat"
                                  for child in ast.walk(filled)):
        yield "iso"


def test_no_new_time_is_written_without_its_clock():
    allowed = {"clock": CLOCK_WITHOUT_ZONE, "iso": ISO_IN_WORDS, "stored": STORED_MOMENT_AS_IS,
               "format": {"makerspaces/local_time.py"}, "template": set(), "bare": BARE_FOR_A_MACHINE,
               "local-iso": LOCAL_ISO_FOR_A_MACHINE}
    found = set()
    for path in APPS.rglob("*.py"):
        name = path.relative_to(APPS).as_posix()
        if "migrations" in name.split("/"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            found |= {f"{name}:{node.lineno}: {kind}" for kind in _faults(node) if name not in allowed[kind]}
    assert not found, "write it with clock_text, or list the file with its reason:\n" + "\n".join(sorted(found))
