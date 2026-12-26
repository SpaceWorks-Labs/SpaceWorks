#!/usr/bin/env python3
"""The `plan` job of the Tests workflow (tests.yml, decision 2385): what this event runs.

Reads the event from the environment (never from shell text) and writes the job outputs: mode
(quick, full, areas or skip) and why, the commit to check out, and the matrix of parts of each job.
Whatever cannot be established (base, history, API) ends in the full run, never in a smaller one.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/ci")]

import affected_tests  # noqa: E402
import test_parts  # noqa: E402

FULL_LABEL = "full-tests"
MAX_PARTS = 8
FILES_PER_PART = 100
MAX_SELECTED = 2000  # 250 files a part, about one full shard; more than this is the full run
MAX_WEB_INPUTS_PER_PART = 40
MAX_WEB_INPUTS = 1000  # more would not fit one environment value: run the whole web suite
SAFE_PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./\[\]-]*$")
PASSED_STEP = "Full suite passed on commit "  # tests.yml writes this; the nightly run looks for it
WORKFLOW = ".github/workflows/tests.yml"
OWN_EVENTS = ("push", "schedule", "workflow_dispatch")  # a pull request run brings its own workflow


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def api(path: str) -> dict:
    request = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}",
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def passed(run: dict, job_name: str, step_name: str = "") -> bool:
    """Did this run of the workflow have a green job (with a step of that name)?"""
    return any(job["name"] == job_name and job["conclusion"] == "success"
               and (not step_name or any(step["name"] == step_name for step in job["steps"]))
               for job in api(f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"])


def already_passed(sha: str) -> bool:
    """A green `full suite` for exactly this commit, from a run nobody outside the repository can write.

    A fork's pull request brings its own workflow and could name a job anything, so only this
    workflow's push, nightly and by-hand runs from this repository count.
    """
    repository = os.environ.get("GITHUB_REPOSITORY")
    try:
        for run in api("actions/workflows/tests.yml/runs?status=success&per_page=40")["workflow_runs"]:
            if (run.get("event") in OWN_EVENTS and run.get("path") == WORKFLOW
                    and (run.get("head_repository") or {}).get("full_name") == repository
                    and passed(run, "full suite", PASSED_STEP + sha)):
                return True
    except Exception as error:  # the API being down must not hide a night's run
        print(f"Could not read earlier runs ({error}); running.", file=sys.stderr)
    return False


def last_green_push(branch: str) -> str:
    """The commit of the newest push run on this branch whose `tests result` was green, or "".

    Not the previous push: a cancelled, failed or unfinished run has not shown its changes to pass.
    """
    try:
        for run in api(f"actions/workflows/tests.yml/runs?branch={branch}&event=push&status=success&per_page=30")[
                "workflow_runs"]:
            if passed(run, "tests result"):
                return run["head_sha"]
    except Exception as error:
        print(f"Could not read earlier runs ({error}).", file=sys.stderr)
    return ""


def is_ancestor(older: str, newer: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=ROOT,
                          capture_output=True).returncode == 0


def changes(base: str, head: str) -> list[str]:
    return [f for f in git("diff", "--name-only", "-z", "--no-renames", base, head, "--").split("\0") if f]


def decide(env: dict) -> tuple[str, str, list[str]]:
    """(mode, reason, changed files)."""
    event = env.get("EVENT_NAME", "")
    if event == "schedule":
        if already_passed(git("rev-parse", "HEAD")):
            return "skip", "the nightly run: this commit already passed a full run", []
        return "full", "the nightly run of dev", []
    if event == "workflow_dispatch":
        if env.get("INPUT_AREAS", "").strip():
            return "areas", "areas chosen by hand", []
        return "full", "started by hand without areas", []
    if event == "pull_request":
        if FULL_LABEL in json.loads(env.get("PR_LABELS") or "[]"):
            return "full", f"the pull request carries the label {FULL_LABEL}", []
        if env.get("PR_ACTION") == "ready_for_review":
            return "full", "the pull request was marked ready for review", []
        if env.get("PR_BASE_REF") == "main" and env.get("PR_DRAFT") != "true":
            return "full", "the pull request into main is not a draft", []
        try:
            base = git("merge-base", env["PR_BASE_SHA"], env["PR_HEAD_SHA"])
            return "quick", f"pull request: changes since {base[:12]}", changes(base, env["PR_HEAD_SHA"])
        except (KeyError, subprocess.CalledProcessError):
            return "full", "the merge base of the pull request could not be found", []
    if event == "push":
        base = last_green_push(env.get("REF_NAME", "dev"))
        if not base or not is_ancestor(base, "HEAD"):
            return "full", "no earlier green push run on this branch is an ancestor of this commit", []
        return "quick", f"push: changes since the last green push run, {base[:12]}", changes(base, "HEAD")
    return "full", f"unexpected event {event!r}", []


def spread(files: list[str], count: int) -> list[list[str]]:
    return [files[i::count] for i in range(count)]


def listed(label: str, files: list[str]) -> dict:
    return {"label": label, "kind": "list", "index": 0, "files": " ".join(files)}


def full_matrices() -> dict:
    shards, slices = test_parts.full_parts()
    return {
        "backend": [{"label": f"{i}/{len(shards)}", "kind": "shard", "index": i, "files": ""}
                    for i in range(1, len(shards) + 1)],
        "rewinds": [{"label": f"{i}/{len(slices)}", "kind": "rewinds", "index": i, "files": ""}
                    for i in range(1, len(slices) + 1)],
        "heavy": True,
        "tombstone": True,
        "web": full_web(),
    }


def full_web() -> list[dict]:
    total = test_parts.WEB_SHARDS
    return [{"label": f"{i}/{total}", "shard": i, "total": total, "files": ""} for i in range(1, total + 1)]


def always_run() -> list[str]:
    lines = (ROOT / "scripts/ci/always_run.txt").read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def guards_only() -> dict:
    """A draft into main whose changes call for the full run: it waits for ready-for-review or the label."""
    guards = always_run()
    return {"backend": [listed("guards", guards)], "rewinds": [], "heavy": False, "tombstone": False, "web": [],
            "counts": {"affected backend files": "not selected (draft into main)", "always-run files": len(guards)},
            "guards_only": True}


def quick_matrices(changed: list[str]) -> tuple[dict | None, str]:
    """(matrices, note). None: the change calls for the full run, and the note says why."""
    selected = affected_tests.backend_selection(changed)
    if selected is None:
        shared = [f for f in changed if affected_tests.SHARED.match(f)]
        why = f"shared code or the test setup changed ({shared[0]})" if shared else (
            "a changed file has no selection rule (the plan log names it)")
        return None, why
    # A deleted test is named by the diff but has nothing to run.
    present = lambda files: [f for f in files if (ROOT / "backend" / f).is_file()]  # noqa: E731
    guards = [] if selected["docs_only"] else present(always_run())
    main = [f for f in present(selected["tests"]) if f not in set(guards)]
    rewinds = present(selected["rewinds"])
    web = affected_tests.frontend(changed)
    if len(web) > MAX_WEB_INPUTS:
        web = ["ALL"]
    paths = main + rewinds + (web if web != ["ALL"] else [])
    if len(main) > MAX_SELECTED:
        return None, f"{len(main)} affected test files, more than a quick run holds ({MAX_SELECTED})"
    if not all(SAFE_PATH.match(p) for p in paths):
        return None, "a changed path has characters the quick run does not pass on"
    count = min(MAX_PARTS, math.ceil(len(main) / FILES_PER_PART))
    backend = [listed(f"affected {i}/{count}", files) for i, files in enumerate(spread(main, count) if count else [], 1)]
    if guards:
        backend.append(listed("guards", guards))
    if web == ["ALL"]:
        web_parts = full_web()
    else:
        total = 2 if len(web) > MAX_WEB_INPUTS_PER_PART else 1 if web else 0
        web_parts = [{"label": f"related {i}/{total}", "shard": i, "total": total, "files": " ".join(web)}
                     for i in range(1, total + 1)]
    rewind_count = min(test_parts.SLICES, len(rewinds))
    return {
        "backend": backend,
        "rewinds": [listed(f"{i}/{rewind_count}", files)
                    for i, files in enumerate(spread(rewinds, rewind_count) if rewind_count else [], 1)],
        "heavy": False,
        "tombstone": bool(selected["tombstone"]),
        "web": web_parts,
        "counts": {"affected backend files": len(main), "always-run files": len(guards),
                   "migration-rewind files": len(rewinds), "web inputs": "all" if web == ["ALL"] else len(web)},
        "left_out": selected["heavy_skipped"],
    }, ""


def plan(env: dict) -> dict:
    mode, reason, changed = decide(env)
    matrices: dict = {"backend": [], "rewinds": [], "heavy": False, "tombstone": False, "web": []}
    if mode == "quick":
        quick, why = quick_matrices(changed)
        draft_into_main = env.get("EVENT_NAME") == "pull_request" and env.get("PR_BASE_REF") == "main"
        if quick is None and draft_into_main:
            matrices, reason = guards_only(), f"draft into main, guards only although {why}; {reason}"
        elif quick is None:
            mode, reason = "full", f"{why}; {reason}"
        else:
            matrices = quick
    if mode == "full":
        matrices = full_matrices()
    return {"mode": mode, "reason": reason, **matrices}


def main() -> int:
    result = plan(dict(os.environ))
    counts = result.pop("counts", {})
    result["summary"] = {"counts": counts, "left_out": result.pop("left_out", []),
                         "guards_only": result.pop("guards_only", False),
                         "parts": {key: len(result[key]) for key in ("backend", "rewinds", "web")}}
    result["ref"] = git("rev-parse", "HEAD")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8", newline="\n") as output:
        for key, value in result.items():
            text = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))
            output.write(f"{key}={' '.join(text.splitlines())}\n")
    print(f"mode: {result['mode']}\nreason: {result['reason']}\n{json.dumps(result['summary'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
