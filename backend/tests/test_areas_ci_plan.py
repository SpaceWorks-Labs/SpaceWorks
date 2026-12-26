"""The Tests workflow's plan (decision 2385): what each event runs, and that the full run loses no test.

No database and no network: git and the API are replaced where a case needs them.
"""
from collections import Counter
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
    monkeypatch.setattr(plan_tests, "push_base", lambda before, branch: before)
    monkeypatch.setattr(plan_tests, "already_passed", lambda tree: False)


@pytest.mark.parametrize("env,mode", [
    ({"EVENT_NAME": "push", "PUSH_BEFORE": "a" * 40}, "quick"),
    ({"EVENT_NAME": "push"}, "full"),
    ({"EVENT_NAME": "push", "PUSH_BEFORE": "0" * 40}, "full"),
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


def test_a_push_whose_previous_commit_is_not_an_ancestor_runs_everything(history, monkeypatch):
    monkeypatch.setattr(plan_tests, "is_ancestor", lambda older, newer: False)
    mode, reason, _ = plan_tests.decide({"EVENT_NAME": "push", "PUSH_BEFORE": "a" * 40})
    assert (mode, "ancestor" in reason) == ("full", True)


def test_a_night_whose_files_already_passed_is_skipped(history, monkeypatch):
    monkeypatch.setattr(plan_tests, "already_passed", lambda tree: True)
    assert plan_tests.decide({"EVENT_NAME": "schedule"})[0] == "skip"


def test_an_unreadable_api_runs_the_night_and_keeps_the_push_base(monkeypatch):
    def down(path):
        raise OSError("unreachable")

    monkeypatch.setattr(plan_tests, "api", down)
    assert plan_tests.already_passed("tree") is False
    assert plan_tests.push_base("a" * 40, "dev") == "a" * 40


def test_a_push_starts_where_the_last_finished_push_run_ended(monkeypatch):
    runs = [{"conclusion": "cancelled", "head_sha": "a"}, {"conclusion": "failure", "head_sha": "older"}]
    monkeypatch.setattr(plan_tests, "api", lambda path: {"workflow_runs": runs})
    monkeypatch.setattr(plan_tests, "is_ancestor", lambda older, newer: True)
    assert plan_tests.push_base("a", "dev") == "older"


def test_only_a_passed_full_suite_of_the_same_tree_counts(monkeypatch):
    job = {"name": "full suite", "conclusion": "success", "steps": [{"name": plan_tests.PASSED_STEP + "one"}]}
    monkeypatch.setattr(plan_tests, "api",
                        lambda path: {"jobs": [job]} if "/jobs" in path else {"workflow_runs": [{"id": 1}]})
    assert (plan_tests.already_passed("one"), plan_tests.already_passed("two")) == (True, False)
    assert JOBS["full-suite"]["steps"][-1]["name"] == plan_tests.PASSED_STEP + "${{ needs.plan.outputs.tree }}"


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
    for name in ("backend", "backend-heavy", "backend-migrations", "backend-tombstone"):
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
