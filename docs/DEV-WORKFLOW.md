# SpaceWorks dev workflow — program state and build conventions

> **This is the how-we-build half of `CLAUDE.md` / `AGENTS.md`.** It was split out when that file
> crossed the harness's memory-file size warning; nothing was dropped in the move. It has no
> `AGENTS.md`-style twin — both names of that document point at this one path, so edit it in place.
>
> Read it before starting a build: it carries who does the work, the worktree and test-harness
> conventions, the dev stack and the isolated test runner. The non-negotiable one-liners are quoted in
> `CLAUDE.md`; everything else (the *why*, and every trap that has already cost a session) is here.

## Where the program stands

- **What has shipped** is in [PROJECT-HISTORY.md](PROJECT-HISTORY.md), and what exists today is in
  [PROJECT-STATUS.md](PROJECT-STATUS.md). Do not keep a second copy of either list here.
- **Commits, pushes and merges.** Work lands on `dev`. Pushing and merging are the owner's call, as
  `CLAUDE.md` states. Ask `git rev-list --count origin/dev..dev` for the unpushed count.
- **Who does the work (Claude or Codex) is stated in one place:** "Working in this repo — the standing rules"
  in `CLAUDE.md`. Run `codex doctor` before relying on Codex.
- **Commit trailers are attribution, not ceremony.** Name Codex in a `Co-Authored-By` trailer only on work
  Codex wrote. This overrides the three-trailer rule in the global config.
- **Scope a review prompt to the delta once a plan is large.** Two reviewers handed a full 900-line plan with
  "verify every claim" ran for over six hours. The same reviewers approved a 48-line diff in minutes.

## Standing build conventions for this program

- **Parallel work via git worktree.** A second track runs in a sibling worktree (e.g. `../IM-nbuild` on its
  own branch) with a dedicated test DB, so two builds don't collide on shared files (`rbac.py`,
  `origin_scope.py`, `admin_api/urls.py`, `openapi-schema.json`, `api.ts`). Worktrees are fresh checkouts →
  **gitignored files (e.g. `backend/.env`) must be copied in**. Cap at 2 heavy builds. At the end, prepare
  and verify the proposed merge, report exactly what would land, then hand it to the owner. **Only the
  owner merges and pushes.** Keep the worktree until the owner has merged; remove it and its dedicated
  test DB only after that handoff is complete.
- **Codex gotchas (only when Codex is in use).** Run Codex with skill-free prompts that skip reading this file, in the **background**
  (`run_in_background:true`) — the 10-min foreground ceiling is too short. Stage-4 = `codex exec review
  --uncommitted` (no `--sandbox`, no custom prompt; findings at the literal tail). If Codex dies with
  Windows `-1073741502` / "host exited during handshake", it's desktop-heap exhaustion — kill **only** codex
  PIDs (never `node.exe` = harness/MCP); a reboot clears it. **Never `git add`/stage before a Codex
  workspace-write run** — a non-empty staged index makes Codex's `apply_patch` silently fail with a
  misleading "workspace/tests/ is read-only" error and no files written. Keep the index clean during
  implementation; only `git add` right before the Stage-4 `codex review` (so it sees new untracked files),
  then `git reset` before the next Codex build.
- **Test harness.** Run `./scripts/dev.sh test [pytest args]`: every invocation creates a unique
  network and disposable Postgres 16 (tmpfs), Redis and MinIO, with no host ports or shared ops mounts.
  The current repository is mounted at `/workspace`, with pytest in `/workspace/backend`; explicit
  test environment values override any mounted `backend/.env`, and three Fernet keys are generated
  inside `spaceworks-backend`. The runner rebuilds that image only when `backend/Dockerfile`,
  `requirements.txt` or the font/runtime build scripts change (label `spaceworks.test-deps`;
  force with `SPACEWORKS_TEST_REBUILD=1`), because the source itself is bind-mounted.
  Cleanup removes all run-labelled containers and the network, including on interruption.
  **Never run two `pytest` procs against one DB** (TRUNCATE-FK teardown races + false concurrency
  failures) and **never run the full suite concurrently with `codex review`** (it runs its own pytest).
  If the full suite is too much for one run, split it by area: `./scripts/dev.sh test --area <name>`,
  or `--area-affected <ref>` for the areas a change touches ([Testing by area](TESTING-BY-AREA.md)).
  **The baseline is ZERO reds** —
  any red is a NEW regression, not background noise. Do not introduce a "known failures" allowance without
  naming the test and the date it was granted.
- **Affected tests for small changes; the full suite is the release gate.** `./scripts/dev.sh
  affected [backend|frontend]` runs only what the change since `AFFECTED_BASE` can reach (default:
  the branch upstream, else the previous commit; never `origin/dev`, which can sit hundreds of
  commits behind a release branch). `scripts/affected_tests.py` selects the pytest files that import a
  changed module or one of its direct importers (model/migration/view/URL/serializer changes widen
  to the whole app; settings, requirements or conftest changes run everything), and the frontend
  uses `vitest related`. Run the full backend and frontend
  suites once before a release.
- **Pre-push hook.** `./scripts/dev.sh hooks` enables `.githooks/pre-push`: repository rules on
  every push, `tsc -b` + ESLint on changed files + related vitest for frontend changes, affected
  pytest for backend changes. A push to `main` is refused unless `SPACEWORKS_FULL_SUITE_PASSED=1`
  says the full regression passed on that commit. `SKIP_PREPUSH=1` skips it once.
- **Local dev topology — everything in Docker with live reload.** `./scripts/dev.sh up --build`.
  The gitignored, machine-specific `docker-compose.override.yml` supplies local port remaps; the
  committed dev layer bind-mounts `./backend` and `./frontend`, runs Django with autoreload and
  `DEBUG=True`, and serves Vite with HMR. Frontend :5000; backend, `/control/` and `/docs/` :8000.
  Secrets come from Compose interpolation (`.env` or exported variables). No host virtualenv is needed.
  First-run keys and the Linux/macOS way to run the parts directly are in `.github/DEVELOPMENT.md`.
  Production-shaped Docker still uses `docker compose up -d --build` (gunicorn + nginx serving the
  baked `dist`); code changes there need a rebuild.

  **`scripts/dev.sh` exists because passing any `-f` to `docker compose` disables the automatic merge
  of `docker-compose.override.yml`.** It spells the chain out as base → override → dev, in that order: the
  override supplies the infrastructure port remaps, and the dev layer must come last so its app-service
  commands, ports and bind mounts win. Other than `up`, `down`, `test`, `affected`, `hooks` and `e2e`, every argument is
  forwarded verbatim to Compose. Three traps this topology already hit:
  - **The base file hands `backend`'s environment to `migrate`/`worker`/`beat` through a YAML anchor**, so a
    patch to `backend` alone never reaches them — the override applies the MinIO host-port rewrite to all
    four (the Celery worker builds public image URLs into outbound mail).
  - **`tsc -b` must not emit `vite.config.js` next to `vite.config.ts`** — Vite resolves `.js` first, so a
    stale artifact silently shadows the real config; `tsconfig.node.json` therefore emits into
    `node_modules/.tmp/`.
  - **The dev frontend must carry its own `image:` tag** (`spaceworks-frontend-dev`): `frontend` is the only
    service overriding `build.target`, so without it both topologies derive the same `spaceworks-frontend`
    name, whichever built last owns the tag, and a later prod `docker compose up -d` **without `--build`**
    silently runs the dev image — `CMD` is `npm run dev`, nginx never starts, `8080->80` points at a dead
    port, and the container sits **unhealthy while its logs read a perfectly normal "VITE ready"**. The
    instant tell is the port: the dev stage is `FROM deps` (no source), so without the dev layer's
    `./frontend:/app` mount there is no `vite.config.ts` and Vite falls back to its default **:5173**
    instead of the configured **:5000**.
- **Migration heads drift.** Specs quote stale migration numbers; always
  `ls backend/apps/<app>/migrations/` and chain off the **actual** leaf, not the spec number. A new
  migration whose dep is a rewound app can break migration-executor tests (rewind the full graph forward in
  the test's `finally`).
- **A migration with `atomic = False` must survive a stop.** It commits step by step and is recorded only at
  the end, so the next update runs every step again. Use the steps of `apps/core/repeatable_migrations.py`,
  write data steps that skip what is done, and give the reason in `REPEATABLE_DATA_STEPS`
  (`tests/deep_migrations/test_stopped_migrations.py`), which fails otherwise. Prefer an atomic migration.
- **A new migration needs its row in `docs/upgrade-to-1.0.0.md`** ("New migrations"), in the same commit;
  `tests/docs/test_docs_upgrade.py` compares the table with the files.

## Running tests on a small machine

The full stack, a backend test run and a frontend run together need more memory than a 16 GB laptop has.

- Run one backend test run at a time, with the dev stack down. Give it named files or an area, not the
  whole `tests` folder.
- Run Vitest with `--maxWorkers=2` or lower, and not beside a backend run.
- Do not kill the client of a running test command to stop it: pytest can keep running inside the container
  and hold its database. Let `dev.sh test` clean up after an interrupt.
- A test must never hold the tenant-migration gate lock across a request on another connection. The two
  sessions then wait for each other.

## Runtime lock and write-admission trackers

- Both trackers are autouse in `backend/conftest.py` and enforce by default. `lock_order_tracker.py`
  observes PostgreSQL lock acquisitions and implicit DML locks at application transaction and
  savepoint boundaries. The AST guard covers source-side FK ordering that PostgreSQL performs
  internally. `write_admission_tracker.py` checks that tenant DML has live admission for its owner
  on the current connection and transaction. An unresolved owner or unsupported DML shape is a finding.
- Use `--lock-order-report=<jsonl>` or `--write-admission-report=<jsonl>` for triage. Both append
  findings with call sites and suppress tracker failures. Add `--write-admission-enforce` to keep
  write-admission failures while collecting its report.
- Use `allow_lock_inversion(reason=...)` and `allow_unadmitted_write(reason=...)` only for deliberate
  test behavior, with a nonempty reason naming the operation. The migration exemption applies only to
  the actual migration-driving test. Keep production exemptions in the tracker registry scoped to an
  exact file, function, SQL operation and table, with a reason for each entry.
- Keep the **write-admission race census** and the route-exercise guard
  (`test_write_admission_race_census.py`, `test_write_admission_route_exercise.py`). Every mounted API
  mutation route/method needs a race case, an existing HTTP test observed by the tracker or a reviewed,
  route-specific exclusion with a registered reason and supporting test where required. The guard
  requires **uncovered = 0**.

## Local development

The topology bullet above explains the dev stack and isolated test runner; this section is the commands.

The dev stack and pytest runner need Docker and Bash on the host; e2e also needs Node/npm and Playwright.
Migrations run automatically as a `depends_on: service_completed_successfully` step, so `up` is the
whole story:

```bash
# Everything — db, redis, minio, Django, Celery worker/beat, Vite — with live reload.
./scripts/dev.sh up --build     # first run; drop --build afterwards
./scripts/dev.sh run --rm --no-deps backend --role management python manage.py seed_demo   # first run only
./scripts/dev.sh logs -f backend
./scripts/dev.sh restart worker beat   # Celery has no autoreload
./scripts/dev.sh down

# After changing package.json, recreate the node_modules volume:
./scripts/dev.sh up --build -V frontend

# Tests use their own database owner, generated keys and disposable infrastructure.
./scripts/dev.sh test
./scripts/dev.sh test tests/backup tests/tenant_migration

# Coverage. Backend: pytest-cov (branch coverage), per app, through the same isolated runner.
./scripts/dev.sh test tests/audit --cov=apps.audit --cov-branch --cov-report=term-missing
# Frontend: @vitest/coverage-v8 on the host; writes frontend/coverage/ (html, json-summary; gitignored).
(cd frontend && npm run test:coverage -- --pool=forks --maxWorkers=2)

# Playwright uses the running dev stack (install frontend deps and Chromium first).
./scripts/dev.sh e2e
```

`tests/backup` and `tests/tenant_migration` are **Docker-only in practice**: they need a PostgreSQL
client whose major equals the server's (16), which `postgres_client.client_binary` looks for under
`/usr/lib/postgresql/{major}/bin` or `/usr/pgsql-{major}/bin`. On a host with neither path
they all refuse with `PostgresClientUnavailable` — the environment, not a regression. The backend
image installs client 16 *and* 17 on purpose (`pg_dump` must be >= every supported source server;
`pg_restore` must be <= the target, because 17+ emits a `transaction_timeout` GUC that 16 rejects).

After `up`, the dev stack has seven long-running containers (db, redis, minio, backend, worker,
beat, frontend). `up` retires any running `spaceworks-live`, waits for orchestration-init, migrate,
orchestration-ready and createbuckets, and removes those four containers only after successful exits.
A failure keeps the containers and prints a `dev.sh logs <svc>` hint. A later `up` recreates them;
`restart` affects long-running services only. `down` keeps volumes unless you pass `-v`.

- Public Inventory page: `http://localhost:5000/m/makerspace/inventory` (makerspace overview: `http://localhost:5000/m/makerspace`)
- API: `http://localhost:8000/api` — Swagger UI at `/docs/`, ReDoc at `/redoc/`, schema at `/schema/`.

## Where tests live (decision 244)

Every test is part of the repository and is committed. None is ever deleted to make a run pass.

| Kind | Location | Run with |
| --- | --- | --- |
| Backend | `backend/tests/<app>/`, one package (with `__init__.py`) per app under `backend/apps/` | `./scripts/dev.sh test tests/<app>` |
| Frontend unit and component | `*.test.ts` / `*.test.tsx` beside the code they cover, under `frontend/src/` | `npm test -- <file> --pool=forks --maxWorkers=1` from `frontend/` |
| End to end | `frontend/e2e/` | `./scripts/dev.sh e2e` |

The layout stays under `backend/tests/` rather than inside each app because the shared `conftest.py` fixtures
and the path-pinned guard tests depend on it.

Cross-cutting suites also live there by purpose rather than by app (`limits_0120/`, `completeness/`,
`parity_0120/`, `open_items_0120/`, `modules/`, `legacy_worktree_imports/`, …). Some small apps are covered
only by those suites and have no folder of their own yet (`boxes`, `printing` and `storage_capabilities`, for example): a new test for one
of them starts its `backend/tests/<app>/` package.

A test that cannot pass in this release because its feature is not in this release is **skip-marked with a
reason that names the missing feature**, never removed:

- Backend: a module-level `pytest.skip("Not in release X: <feature>", allow_module_level=True)` placed
  before the imports that would fail.
- Frontend: `it.skip(...)` / `describe.skip(...)`, or the file lives under `frontend/legacy-worktree-imports/`,
  which `frontend/vite.config.ts` excludes from the run.

Each feature gets condition coverage: module or capability on and off, each role allowed and refused, the
happy path, validation errors, idempotency or concurrency where relevant, cross-space isolation, and money and
session rules where money is involved. Run the changed and affected areas, not the whole suite, while
working; run the full suite once before a release.

For named area selectors (`./scripts/dev.sh test --area events --area bookings`), affected-area
selection, frontend area runs and the optional CI input, see [Testing by area](TESTING-BY-AREA.md).

## Mutation testing of the core (decision 457)

The release waits until no mutant survives in the core: the request workflow (`hardware_requests/*workflow*`,
`request_lifecycle`), inventory availability math, `accounts/rbac*`, the payments ledger and charge seams,
evidence consumption/finalization, the module gates, and the frontend gate/permission helpers. A surviving mutant is
a condition no test pins; it gets an exact-assertion test, or a written argument that it is equivalent.

- **Backend:** `scripts/mutation/mutate.py` runs in the isolated test runner (`TEST_ENTRYPOINT=python bash
  scripts/dev.sh test /workspace/scripts/mutation/mutate.py --name <n> --files <paths under backend/> --test-dirs
  <dirs> --test-regex <regex>`). It runs the selected tests once under per-test coverage, then swaps each mutant's
  code into the live function and runs only the tests that cover that line. `--only <json>` re-runs earlier survivors,
  `--shard i/n` splits the mutants. It is heavy: use CI, not the laptop.
- **CI:** `.github/workflows/mutation.yml` triggers only on pushes to `lane/mut-*` branches. Push `HEAD:refs/heads/lane/mut-N`,
  then `gh run list --branch lane/mut-N` / `gh run view <id>`; survivors print as `SURVIVOR [...]` lines and the JSON is an artifact.
- **Frontend:** `cd frontend && npx stryker run` (config `stryker.config.json`, tests narrowed by
  `vitest.mutation.config.ts`); the report is `frontend/reports/mutation/`.

## The `live` service (SSE)

`docker-compose.yml` and `docker-compose.prod.yml` run a second backend process, `live`
(`spaceworks-live`), that serves only `/api/v1/live/`: gunicorn `-k gthread --timeout 0` and **no**
`--max-requests`, because recycling a worker severs every open stream. `frontend/nginx.conf` routes
`/api/v1/live/` to it above the `/api/` block with buffering off. The dev layer puts `live` behind the
`prod-only` profile; the Vite proxy sends `/api/v1/live/` to the single runserver, which works for development
but holds a runserver thread per open tab. `LIVE_REDIS_URL` defaults to the Celery broker; empty (or the
eager, broker-less local flow) makes the endpoint answer 503 and the console keeps polling.

## End-to-end tests (Playwright)

`frontend/e2e/` drives a REAL stack — never mocks — and pins the Hard Rules through a browser and a real
presigned upload to object storage. `./scripts/dev.sh up --build`, then `./scripts/dev.sh e2e`
is the local recipe before pushing. Install host frontend dependencies with `cd frontend && npm ci`
and Chromium with `npx playwright install --with-deps chromium` first. The script polls the running
Django :8000 health endpoint and Vite :5000 for up to 60 seconds, runs `seed_e2e --overlap --write-json`
in backend, copies the seed JSON to `frontend/e2e/.seed.json`, and passes its native host path to
Playwright. The dev-only login throttle defaults to 200/min because the suite signs in repeatedly
from one IP. Seeding (`seed_e2e`, `seed_showcase`) refuses unless `DEBUG=True` and
`SPACEWORKS_ALLOW_DEMO_SEED=true`; `dev.sh e2e` passes that opt-in on its one `compose exec` call only, and no
compose file or env example sets it, so a stray seed cannot run against a real stack.

Each seed run creates a fresh random `e2e-<token>` tenant with users and immutable workflow records;
those tenants accumulate in the persistent dev database, isolated from other data. `dev.sh down -v`
wipes that database when wanted. Seed identifiers are loaded by
`frontend/e2e/helpers.ts` from the output of
`backend/apps/operations/management/commands/seed_e2e.py`.

Run the overlap sweep with `./scripts/dev.sh e2e ui-overlap`. The mail flows use Django's console email
backend. `frontend/e2e/consoleMail.ts` reads backend and worker logs, matches newly emitted messages by
recipient and subject, and extracts the codes and links used by the browser. Keep the console backend
active for that dev run. The seed captures a signed unsubscribe message for the HTTP-only dev setup.

Start the dev stack with `MANAGED_PLANS_ENABLED=True` and `PUBLIC_SPACE_REQUESTS_ENABLED=True` for the
managed hosting cases. Run `E2E_OVERLAP_MANAGED=1 ./scripts/dev.sh e2e ui-overlap` to enable Playwright's
`managed-overlap` project and include those cases.

Journeys J19 (online payment) and J28 (signed webhooks) talk to stand-ins that the specs start on your machine.
Start the dev stack with both addresses and `DEBUG=True` (the worker needs it too):

```bash
DEBUG=True RAZORPAY_API_ROOT=http://host.docker.internal:5199/v1 \
  WEBHOOK_TEST_RECEIVER=http://host.docker.internal:5198 ./scripts/dev.sh up --build
```

`RAZORPAY_API_ROOT` replaces the payment provider's address, so no call reaches a real provider.
`WEBHOOK_TEST_RECEIVER` allows that one exact origin besides public https. Both accept only a local address, and with
`DEBUG` off the settings refuse to load (`config/settings_standins.py`), so a server that names one does not start.

Unit-level accessibility checks use `frontend/src/test/axe.ts` (jsdom cannot compute
colour contrast; `e2e/a11y.spec.ts` covers that in Chromium).

Run tests locally before pushing (`.githooks/pre-push`; `./scripts/dev.sh hooks` enables it):
`./scripts/dev.sh affected` for everyday changes, and `./scripts/dev.sh test`, `npm test` and
`./scripts/dev.sh e2e` as the full regression before a release. GitHub Actions also runs the committed
suites: `.github/workflows/tests.yml` runs the backend suite in 24 shards (each must fit
GitHub's 4-hour job limit; 8 did not), the migration-rewind tests one file per job (three per process were
OOM-killed), the two slowest census files (role matrix D07, factory D02) one per job (decision 1589), and the tombstone profile, all through the same isolated `scripts/dev.sh test` runner, plus the
whole vitest suite, on PRs into `main`/`dev`, pushes to `dev`
and by hand (Playwright e2e stays local: it needs the dev stack). The release workflow builds/publishes backend/frontend images, creates the GitHub Release, promotes rolling
tags and optionally deploys through the self-hosted runner; `security-audit.yml` runs `pip-audit`
when the requirements change and weekly.

## CI checks (`.github/workflows/checks.yml`)

The **Checks** workflow runs on every PR into `main` or `dev`, on pushes to `dev`, and by hand. It runs
**checks only** (owner decision #108), so a green Checks run is not a test run; the committed suites run
in the separate **Tests** workflow (`tests.yml`, decision 244). Its four jobs are the required status checks on `main`, plus `version-bump` (below, PRs into `main` only); keep their names:

- **`version-bump`** — pull requests into `main` only: `scripts/ci/check_version_bump.py` requires `VERSION` to be strictly higher than `main`'s, 
  the settings/OpenAPI/README version strings to match, `docs/release-<VERSION>.md` to exist and no `v<VERSION>` tag to exist yet. 
  `release.yml` repeats the "VERSION changed" check on every push to `main`. Bump with `sh scripts/bump-version.sh <new-version>`; 
  see `docs/project/release-process.md`.
- **`frontend`** — `npm ci`, then `npx tsc -b` and `npm run lint` side by side (ESLint,
  `frontend/eslint.config.js`: the recommended JS and typescript-eslint rules plus the rules of
  hooks; `exhaustive-deps` only warns, and the test suites are not linted), then
  `npm run build:bundle` (Vite + the PWA verify script; `npm run build` would type-check again).
- **`backend`** — Python 3.12 from `.github/actions/backend-python` (a virtualenv cached by the
  `requirements.txt` hash), `scripts/ci/lint_backend.sh` (ruff, errors only: syntax, undefined names,
  redefinitions, repeated dict keys; style rules are not enforced),
  `manage.py check`, `manage.py makemigrations --check --dry-run`. Settings
  get dummy values plus keys from `scripts/ci/throwaway_keys.py` (`SECRET_KEY` and the
  Fernet keys, including the mandatory `PII_MASTER_KEY`); no database or service is started.
- **`contracts`** — regenerates the OpenAPI snapshot (`spectacular --format openapi-json`) and fails on
  any diff with `frontend/openapi-schema.json`; reruns `npm run generate:api` and fails if
  `frontend/src/generated/api.ts` changes; runs `validate_catalog()`, so a stale
  `CATALOG_SCHEMA_SHA256` fails here.
- **`rules`** — `scripts/ci/check_rules.py`: the 300-line ceiling over tracked, non-migration, non-test,
  non-generated source files in `backend/apps`, `backend/config` and `frontend/src`, with an empty
  allowlist. It also checks `CLAUDE.md` == `AGENTS.md` and enforces
  no tracked plans, prompts, hand-offs, lane notes or research notes (#148b; `planning_reason` lists the
  folders and note names it refuses, help articles excepted, and `.gitignore` carries the same patterns).

Run the rules locally with `python scripts/ci/check_rules.py` from anywhere in the repo; it measures
tracked files only. The backend and contracts commands need Linux
(`apps/backup` imports `fcntl`), so run them in a `python:3.12-slim` container or the backend image
rather than a Windows venv, with the same dummy env the workflow sets.


## README gallery rule (design system 12.4)

*Added 14 November 2026. Mirrors product rules 12.4 in the Space Works Design System repository.*

The SpaceWorks README shows its features and staff dashboards, the best single screen per area, and **every
screenshot is a light and dark pair**: a `<picture>` with `<source media="(prefers-color-scheme: dark)">` for the
`-dark.webp` file and the `-light.webp` file as the `<img>`, in `docs/readme/screens/`. It also carries the module
inventory (every module, its gates, its money, what happens when it is off) and the module connection map, drawn
only from real dependencies and links. Capture the set with `scripts/readme/capture-staff-dashboards.mjs` against
the seeded showcase space, look at each image before choosing it, and never link an image that does not exist.
The design system's own README follows the same rule with its best screen per component or pattern area.
