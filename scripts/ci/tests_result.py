#!/usr/bin/env python3
"""The last jobs of the Tests workflow (tests.yml, decision 2385): one verdict and a summary.

  tests_result.py          `tests result`: fails if the plan or any job it needed failed or was cancelled
  tests_result.py --full   `full suite`: passes only if every job of the full run ran and passed

NEEDS is toJSON(needs) of the job; MODE, REASON and SUMMARY are the plan's outputs.
"""
from __future__ import annotations

import json
import os
import sys

FULL_JOBS = ("plan", "contracts", "backend", "backend-heavy", "backend-migrations", "backend-tombstone",
             "backend-rls", "frontend")


def failures(needs: dict, full: bool) -> list[str]:
    results = {name: job.get("result") for name, job in needs.items()}
    if full:
        return [f"{name}: {results.get(name, 'missing')}" for name in FULL_JOBS if results.get(name) != "success"]
    bad = [f"{name}: {result}" for name, result in results.items() if result in ("failure", "cancelled")]
    if results.get("plan") != "success" and not bad:
        bad.append(f"plan: {results.get('plan', 'missing')}")
    return bad


def report(mode: str, reason: str, summary: dict, needs: dict, bad: list[str]) -> str:
    lines = [f"## Tests: {mode or 'no plan'}", "", f"Why: {reason or 'the plan job did not finish'}", ""]
    for name, value in summary.get("counts", {}).items():
        lines.append(f"- {name}: {value}")
    lines += [f"- {name}: {job.get('result')}" for name, job in needs.items()]
    if mode in ("quick", "areas"):
        lines += ["", "**The full suite did NOT run.** Mark the pull request ready for review or add the "
                      "label `full-tests` before a merge into main."]
    if summary.get("guards_only"):
        lines += ["", "**Affected tests were NOT run, only the always-run guards** (draft into main whose changes "
                      "call for the full run)."]
    if summary.get("left_out"):
        lines += ["", "Affected but only run by the full suite: " + ", ".join(summary["left_out"])]
    if mode == "skip":
        lines += ["", "Nothing was run."]
    lines += ["", "Failed: " + "; ".join(bad) if bad else "Every job that ran passed."]
    return "\n".join(lines) + "\n"


def main() -> int:
    full = "--full" in sys.argv[1:]
    mode = os.environ.get("MODE", "")
    needs = json.loads(os.environ["NEEDS"])
    if full and mode != "full":
        print("This run did not ask for the full suite.")
        return 0
    bad = failures(needs, full)
    text = report(mode, os.environ.get("REASON", ""), json.loads(os.environ.get("SUMMARY") or "{}"), needs, bad)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as sink:
            sink.write(text)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
