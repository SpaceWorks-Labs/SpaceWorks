"""Every failure a self-host move records has its own sentence on the superadmin's screen (B08-r2 F7)."""
import inspect
from pathlib import Path
import re

from apps.tenant_migration import gate_errors, selfhost_move, selfhost_move_recovery
from apps.tenant_migration.move_window import MoveWindowClosed
from apps.tenant_migration.protocol_errors import ClosureAdmissionError, ClosureChangedError

SCREEN = Path(__file__).resolve().parents[3] / "frontend/src/features/staff/platformParity/SelfhostMovesSection.tsx"
RAISED_BY_AN_EXPORT = (
    MoveWindowClosed, ClosureAdmissionError, ClosureChangedError, gate_errors.SourceMigrationGateClosed,
    gate_errors.SourceMigrationGateUnavailable, gate_errors.SourceMigrationOwnershipError,
)


def test_every_recorded_failure_code_has_a_sentence():
    codes = {error.code for error in RAISED_BY_AN_EXPORT} | {selfhost_move_recovery.INTERRUPTED}
    codes |= set(re.findall(r'failure="(\w+)"', inspect.getsource(selfhost_move.run_export)))
    codes |= set(re.findall(r'MoveConflict\("(\w+)"', inspect.getsource(selfhost_move.platform_move_recipient)))
    assert {"actor_missing", "platform_key_missing", "platform_key_retired"} <= codes
    labelled = set(re.findall(r"^    (\w+): t`", SCREEN.read_text(encoding="utf-8"), re.M))
    assert codes - labelled == set()


def test_the_window_refusal_uses_the_words_of_the_screen():
    assert str(MoveWindowClosed()) == "Open personal data access for this space first."
