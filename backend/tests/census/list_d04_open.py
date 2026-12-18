"""Read-only: write the EXACT runtime list of open D04 rows to handover/reports/codex/D04-OPEN.txt (no pytest truncation).

An open row is exactly what ``test_time_census_D04.gap_parameters`` yields: an inventoried operation that is neither a
registered CASE (static shard or derived family) nor a re-derived BEHAVIOR_EXEMPTION - i.e. every id the boundary-proof
test would fail on. It uses the census's own collection code (``registry_census_D04`` / ``inventory_census_D04``), so it
cannot drift from what the real run does. Writes nothing else, needs no database.

Run through the isolated runner (explicit path, the file is not named test_*):
  TESTLOCK_SLOTLIST="2 4" TESTLOCK_EXTRA_SLOTS="2 4" bash <testlock.sh> <log> tests/census/list_d04_open.py -q
The file lands in the slot container's tree, so the test also prints the whole list to stdout (-s) and the wrapper copies
nothing: read the list from the testlock log between the OPEN-BEGIN / OPEN-END markers, or set D04_OPEN_OUT.
"""
import os
from collections import Counter
from pathlib import Path

from tests.areas import owners_for_app
from tests.census.inventory_census_D04 import census
from tests.census.registry_census_D04 import BEHAVIOR_EXEMPTIONS, CASES

DEFAULT_OUT = Path(__file__).resolve().parents[3] / "handover" / "reports" / "codex" / "D04-OPEN.txt"


def open_rows():
    """[(key, app, areas)] for every inventoried operation without a proof or a re-derived exemption."""
    rows = []
    for operation in census()[0]:
        if operation.key in CASES or operation.key in BEHAVIOR_EXEMPTIONS:
            continue
        path = (operation.key.removeprefix("beat::").replace(".", "/")
                if operation.key.startswith("beat::") else operation.path)
        parts = path.split("/")
        app = parts[1] if path.startswith("apps/") else parts[0]
        areas = ",".join(owners_for_app(app)) if path.startswith("apps/") else ""
        rows.append((operation.key, app, areas))
    return sorted(rows)


def render(rows):
    counts = Counter(app for _key, app, _areas in rows)
    lines = [f"# D04 open rows: {len(rows)}", "# per-app counts"]
    lines += [f"#   {app}: {count}" for app, count in sorted(counts.items())]
    lines += ["# key<TAB>app<TAB>areas"] + [f"{key}\t{app}\t{areas}" for key, app, areas in rows]
    return "\n".join(lines) + "\n"


def test_write_open_list():
    text = render(open_rows())
    out = Path(os.environ.get("D04_OPEN_OUT", DEFAULT_OUT))
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
    except OSError:
        pass  # inside the runner container the host path may not exist; the stdout copy below is authoritative
    print("OPEN-BEGIN\n" + text + "OPEN-END")
