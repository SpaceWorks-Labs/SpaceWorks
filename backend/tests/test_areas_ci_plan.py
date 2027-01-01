"""The Tests workflow's plan (decision 2385): what each event runs, and that the full run loses no test.

No database and no network: git and the API are replaced where a case needs them.
"""
from collections import Counter
import os
from pathlib import Path
import re
import sys

import pytest
import yaml

from tests.areas import BACKEND, ROOT

sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/ci")]

import plan_tests  # noqa: E402
import test_parts as parts  # noqa: E402
import tests_result  # noqa: E402

WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
TRIGGERS = WORKFLOW[True]  # YAML 1.1 reads the key `on` as a boolean
JOBS = WORKFLOW["jobs"]


def on_disk():
    return sorted(p.relative_to(BACKEND).as_posix() for p in (BACKEND / "tests").rglob("test_*.py")
                  if "__pycache__" not in p.parts)


def test_the_full_run_covers_every_test_file_exactly_once():
    shards, slices = parts.full_parts()
    tombstone = [f for f in on_disk() if f.startswith("tests/tombstone/")]  # its job runs the folder
    everything = [f for part in shards + slices for f in part] + list(parts.HEAVY) + tombstone
    assert [f for f, times in Counter(everything).items() if times > 1] == []
    assert sorted(everything) == on_disk()
    assert (len(shards), len(slices) <= parts.SLICES) == (24, True)


def test_the_workflow_runs_the_parts_the_splitter_leaves_to_it():
    assert [row["file"] for row in JOBS["backend-heavy"]["strategy"]["matrix"]["include"]] == list(parts.HEAVY)
    assert JOBS["backend-tombstone"]["steps"][-1]["run"].endswith("tests/tombstone")
    full = plan_tests.full_matrices()
    assert [row["index"] for row in full["backend"]] == list(range(1, 25))
    assert [(row["shard"], row["total"]) for row in full["web"]] == [(1, 3), (2, 3), (3, 3)]
    assert full["heavy"] and full["tombstone"]


def test_a_part_without_files_is_refused(tmp_path, monkeypatch):
    for name, value in (("KIND", "list"), ("INDEX", "0"), ("FILES", "  ")):
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "argv", ["test_parts.py", "write", str(tmp_path / "part.txt")])
    assert parts.main() == 1
    assert not (tmp_path / "part.txt").exists()
    monkeypatch.setenv("FILES", "tests/a.py tests/b.py")
    assert parts.main() == 0
    assert (tmp_path / "part.txt").read_bytes() == b"tests/a.py\ntests/b.py\n"


@pytest.fixture
def history(monkeypatch):
    """A repository where every commit is an ancestor and one file changed."""
    monkeypatch.setattr(plan_tests, "git", lambda *args: "b" * 40)
    monkeypatch.setattr(plan_tests, "is_ancestor", lambda older, newer: True)
    monkeypatch.setattr(plan_tests, "changes", lambda base, head: [f"{base[:1]}..{head[:4]}"])
    monkeypatch.setattr(plan_tests, "last_green_push", lambda branch: "a" * 40)
    monkeypatch.setattr(plan_tests, "already_passed", lambda tree: False)


@pytest.mark.parametrize("env,mode", [
    ({"EVENT_NAME": "push"}, "quick"),
    ({"EVENT_NAME": "pull_request", "PR_BASE_SHA": "a" * 40, "PR_HEAD_SHA": "head", "PR_LABELS": "[]"}, "quick"),
    ({"EVENT_NAME": "pull_request", "PR_LABELS": '["bug","full-tests"]'}, "full"),
    ({"EVENT_NAME": "pull_request", "PR_LABELS": "[]"}, "full"),  # no base commit
    ({"EVENT_NAME": "pull_request", "PR_BASE_REF": "main", "PR_DRAFT": "true", "PR_BASE_SHA": "a" * 40,
      "PR_HEAD_SHA": "head"}, "quick"),
    ({"EVENT_NAME": "pull_request", "PR_BASE_REF": "main", "PR_DRAFT": "false"}, "full"),
    ({"EVENT_NAME": "pull_request", "PR_BASE_REF": "main", "PR_DRAFT": "true", "PR_LABELS": '["full-tests"]'}, "full"),
    ({"EVENT_NAME": "pull_request", "PR_BASE_REF": "dev", "PR_ACTION": "ready_for_review"}, "full"),
    ({"EVENT_NAME": "schedule"}, "full"),
    ({"EVENT_NAME": "workflow_dispatch", "INPUT_AREAS": ""}, "full"),
    ({"EVENT_NAME": "workflow_dispatch", "INPUT_AREAS": "events"}, "areas"),
])
def test_each_event_gets_its_mode(history, env, mode):
    assert plan_tests.decide(env)[0] == mode


@pytest.mark.parametrize("green,ancestor", [("", True), ("a" * 40, False)])
def test_a_push_without_a_green_ancestor_to_compare_with_runs_everything(history, monkeypatch, green, ancestor):
    # Nothing green yet, the API down, or a force push that left the last green commit behind.
    monkeypatch.setattr(plan_tests, "last_green_push", lambda branch: green)
    monkeypatch.setattr(plan_tests, "is_ancestor", lambda older, newer: ancestor)
    assert plan_tests.decide({"EVENT_NAME": "push", "PUSH_BEFORE": "b" * 40})[0] == "full"


def test_a_night_whose_commit_already_passed_is_skipped(history, monkeypatch):
    monkeypatch.setattr(plan_tests, "already_passed", lambda sha: True)
    assert plan_tests.decide({"EVENT_NAME": "schedule"})[0] == "skip"


def fake_api(monkeypatch, runs, jobs):
    """Runs newest first; jobs by run id."""
    monkeypatch.setattr(plan_tests, "api", lambda path: {"jobs": jobs.get(int(path.split("/")[2]), [])}
                        if "/jobs" in path else {"workflow_runs": runs})


def job(name, step="", conclusion="success"):
    return {"name": name, "conclusion": conclusion, "steps": [{"name": step}]}


def test_an_unreadable_api_runs_the_night_and_the_full_push(monkeypatch):
    def down(path):
        raise OSError("unreachable")

    monkeypatch.setattr(plan_tests, "api", down)
    assert plan_tests.already_passed("sha") is False
    assert plan_tests.last_green_push("dev") == ""


def test_a_push_starts_at_the_last_run_whose_result_was_green(monkeypatch):
    runs = [{"id": 1, "head_sha": "plan-failed"}, {"id": 2, "head_sha": "green"}]
    fake_api(monkeypatch, runs, {1: [job("tests result", conclusion="failure")], 2: [job("tests result")]})
    assert plan_tests.last_green_push("dev") == "green"


OWN_RUN = {"id": 1, "event": "schedule", "path": ".github/workflows/tests.yml",
           "head_repository": {"full_name": "org/repo"}}


@pytest.mark.parametrize("change,sha,expected", [
    ({}, "one", True),
    ({"event": "workflow_dispatch"}, "one", True),
    ({}, "two", False),
    ({"event": "pull_request"}, "one", False),
    ({"head_repository": {"full_name": "fork/repo"}}, "one", False),
    ({"path": ".github/workflows/other.yml"}, "one", False),
])
def test_only_this_repositorys_own_full_run_of_the_same_commit_skips_the_night(monkeypatch, change, sha, expected):
    monkeypatch.setenv("GITHUB_REPOSITORY", "org/repo")
    fake_api(monkeypatch, [{**OWN_RUN, **change}], {1: [job("full suite", plan_tests.PASSED_STEP + "one")]})
    assert plan_tests.already_passed(sha) is expected
    assert JOBS["full-suite"]["steps"][-1]["name"] == plan_tests.PASSED_STEP + "${{ needs.plan.outputs.ref }}"


def test_every_node_test_file_in_the_repository_runs():
    found = set()
    for folder, below, files in os.walk(ROOT):
        # A folder with its own .git is another repository (the design-system submodule, not checked out on CI).
        below[:] = [d for d in below if d not in ("node_modules", "dist", ".venv", ".git", ".claude")
                    and not (Path(folder) / d / ".git").exists()]
        found |= {(Path(folder) / f).relative_to(ROOT).as_posix() for f in files
                  if f.endswith((".test.mjs", ".test.cjs", ".test.js"))}
    for job in ("contracts", "areas"):
        command = next(s["run"] for s in JOBS[job]["steps"] if "node --test" in s.get("run", ""))
        patterns = command.split("node --test", 1)[1].split(";;")[0].split()
        run = {p.relative_to(ROOT).as_posix() for pattern in patterns for p in ROOT.glob(pattern)}
        assert found - run == set(), job
    assert all(plan_tests.affected_tests.NODE_SUITES.match(f) for f in found)


def test_the_node_suites_run_in_every_run_and_verdicts_carry_results_only():
    assert JOBS["contracts"]["if"] == "${{ needs.plan.outputs.mode == 'quick' || needs.plan.outputs.mode == 'full' }}"
    assert "backend/tests/docs/*.test.cjs" in JOBS["contracts"]["steps"][-1]["run"]
    assert "contracts" in tests_result.FULL_JOBS
    for name in ("result", "full-suite"):
        sent = next(step["env"]["NEEDS"] for step in JOBS[name]["steps"] if "env" in step)
        assert "toJSON" not in sent
        assert all(f"needs.{needed}.result" in sent for needed in JOBS[name]["needs"])


def test_a_guards_only_summary_says_the_affected_tests_were_not_run():
    text = tests_result.report("quick", "draft", {"guards_only": True}, {}, [])
    assert "Affected tests were NOT run" in text


def selection(**change):
    empty = {"tests": [], "rewinds": [], "tombstone": [], "heavy_skipped": [], "docs_only": False}
    return {**empty, **change}


def quick(monkeypatch, changed, chosen, web=()):
    monkeypatch.setattr(plan_tests.affected_tests, "backend_selection", lambda files: chosen)
    monkeypatch.setattr(plan_tests.affected_tests, "frontend", lambda files: list(web))
    return plan_tests.quick_matrices(changed)


@pytest.mark.parametrize("count,expected", [(0, 0), (1, 1), (100, 1), (101, 2), (800, 8), (2000, 8)])
def test_parts_follow_the_number_of_selected_files(monkeypatch, count, expected):
    guards = set(plan_tests.always_run())
    main = [f for f in on_disk() if f not in guards and not f.startswith("tests/tombstone/")][:count]
    matrices, _ = quick(monkeypatch, ["backend/apps/events/x.py"], selection(tests=main))
    affected = [row for row in matrices["backend"] if row["label"].startswith("affected")]
    assert len(affected) == expected
    assert all(row["files"] for row in matrices["backend"])
    assert sum(len(row["files"].split()) for row in affected) == count
    assert matrices["backend"][-1]["label"] == "guards"


def test_nothing_selected_makes_no_job(monkeypatch):
    matrices, _ = quick(monkeypatch, ["docs/a.md"], selection(docs_only=True))
    assert (matrices["backend"], matrices["rewinds"], matrices["web"]) == ([], [], [])
    assert (matrices["heavy"], matrices["tombstone"]) == (False, False)


def test_too_much_or_shared_becomes_the_full_run(monkeypatch):
    many = [f for f in on_disk() if not f.startswith("tests/tombstone/")][:2100]
    assert quick(monkeypatch, ["backend/apps/events/x.py"], selection(tests=many))[0] is None
    matrices, why = quick(monkeypatch, ["backend/config/settings.py"], None)
    assert (matrices, "backend/config/settings.py" in why) == (None, True)


def test_a_draft_into_main_with_shared_changes_stays_quick_with_the_guards(history, monkeypatch):
    monkeypatch.setattr(plan_tests.affected_tests, "backend_selection", lambda files: None)
    monkeypatch.setattr(plan_tests.affected_tests, "SHARED", re.compile("."))
    env = {"EVENT_NAME": "pull_request", "PR_BASE_SHA": "a" * 40, "PR_HEAD_SHA": "head", "PR_DRAFT": "true"}
    result = plan_tests.plan({**env, "PR_BASE_REF": "main"})
    assert (result["mode"], [row["label"] for row in result["backend"]]) == ("quick", ["guards"])
    assert (result["web"], result["heavy"]) == ([], False)
    assert plan_tests.plan({**env, "PR_BASE_REF": "dev"})["mode"] == "full"


def test_the_parts_load_the_shared_image_and_still_run_without_it():
    for name in ("backend", "backend-heavy", "backend-migrations", "backend-tombstone", "backend-rls"):
        assert JOBS[name]["needs"] == ["plan", "test-image"], name
        assert JOBS[name]["if"].startswith("${{ !cancelled() && needs.plan.result == 'success'"), name
        assert any(step.get("uses") == "./.github/actions/test-image" for step in JOBS[name]["steps"]), name
    action = yaml.safe_load((ROOT / ".github/actions/test-image/action.yml").read_text(encoding="utf-8"))
    builds = [step for step in action["runs"]["steps"] if "uses" in step]
    assert all(step["continue-on-error"] and re.search(r"@[0-9a-f]{40}$", step["uses"]) for step in builds)
    inputs = re.search(r"local inputs=\(([^)]*)\)", (ROOT / "scripts/dev.sh").read_text(encoding="utf-8"))[1]
    assert f"cat {inputs} | sha256sum" in action["runs"]["steps"][0]["run"]


def test_rewinds_get_one_file_each_and_shared_web_config_runs_all_web_shards(monkeypatch):
    _, slices = parts.full_parts()
    rewinds = [f for part in slices for f in part][:3]
    matrices, _ = quick(monkeypatch, ["frontend/package.json"], selection(rewinds=rewinds), web=["ALL"])
    assert [row["files"] for row in matrices["rewinds"]] == rewinds
    assert [row["files"] for row in matrices["web"]] == ["", "", ""]


def test_the_always_run_list_names_real_files_and_no_heavy_census():
    listed = plan_tests.always_run()
    assert [f for f in listed if not (BACKEND / f).is_file()] == []
    assert len(listed) == len(set(listed))
    assert not set(listed) & set(parts.HEAVY)


@pytest.mark.parametrize("results,quick_bad,full_bad", [
    ({"plan": "success", "backend": "success", "backend-heavy": "skipped"}, [], True),
    ({"plan": "success", "backend": "failure"}, ["backend: failure"], True),
    ({"plan": "success", "frontend": "cancelled"}, ["frontend: cancelled"], True),
    ({"plan": "failure", "backend": "skipped"}, ["plan: failure"], True),
    ({"plan": "skipped"}, ["plan: skipped"], True),
    (dict.fromkeys(tests_result.FULL_JOBS, "success"), [], False),
])
def test_the_result_fails_on_a_failed_part_and_full_needs_every_job(results, quick_bad, full_bad):
    needs = {name: {"result": result} for name, result in results.items()}
    assert tests_result.failures(needs, full=False) == quick_bad
    assert bool(tests_result.failures(needs, full=True)) is full_bad


def test_a_quick_summary_says_the_full_suite_did_not_run():
    text = tests_result.report("quick", "push", {"counts": {"affected backend files": 3}}, {}, [])
    assert "**The full suite did NOT run.**" in text
    assert "affected backend files: 3" in text
    assert "did NOT run" not in tests_result.report("full", "nightly", {}, {}, [])


def test_workflow_triggers_verdicts_and_permissions():
    assert TRIGGERS["pull_request"]["types"] == ["opened", "synchronize", "reopened", "labeled", "ready_for_review"]
    assert TRIGGERS["push"]["branches"] == ["dev"] and TRIGGERS["schedule"]
    assert WORKFLOW["permissions"] == {"contents": "read"}
    assert JOBS["plan"]["permissions"] == {"contents": "read", "actions": "read"}
    suites = set(JOBS) - {"result", "full-suite"}
    for job in ("result", "full-suite"):
        assert set(JOBS[job]["needs"]) == suites
        assert JOBS[job]["if"] == "${{ always() }}"
    assert set(tests_result.FULL_JOBS) == suites - {"areas", "test-image"}
    assert "'full suite'" in JOBS["full-suite"]["name"]


def test_actions_are_pinned_jobs_time_out_and_no_event_value_reaches_a_shell():
    for name, job in JOBS.items():
        assert job["timeout-minutes"], name
        for step in job["steps"]:
            if "uses" in step and not step["uses"].startswith("./"):
                assert re.search(r"@[0-9a-f]{40}$", step["uses"]), step["uses"]
            assert "${{" not in step.get("run", "").replace("${{ matrix.", ""), (name, step.get("name"))


def test_a_full_run_switches_the_release_guards_on_and_dev_sh_passes_the_switch_in():
    step = JOBS["backend"]["steps"][-1]
    assert step["env"]["FLOW_GUARD_RELEASE"] == "${{ needs.plan.outputs.mode == 'full' && '1' || '' }}"
    runner = (ROOT / "scripts/dev.sh").read_text(encoding="utf-8")
    assert 'TEST_ENV+=(-e "FLOW_GUARD_RELEASE=$FLOW_GUARD_RELEASE")' in runner


def test_a_full_run_runs_the_row_level_security_files_as_the_runtime_role():
    job = JOBS["backend-rls"]
    assert "needs.plan.outputs.mode == 'full'" in job["if"]
    command = job["steps"][-1]["run"]
    assert "--narrow-role" in command
    for path in (word for word in command.split() if word.startswith("tests/")):
        assert (ROOT / "backend" / path).exists(), path
    assert "tests/_narrow" in command
