# Testing by area

Area selection is an iteration tool; the full backend, frontend and end-to-end runs remain the release gate.
`backend/tests/areas.py` owns backend area names, test-path globs, app ownership, frontend-feature ownership for
affected selection, and dependency expansion. Module areas are derived from `makerspaces/module_registry*.py`.
`frontend/src/test/areas.ts` maps those same names to Vitest directory filters. A drift guard compares the names.

## Run locally

```bash
python backend/tests/areas.py --list
./scripts/dev.sh test --area events
./scripts/dev.sh test --area events --area bookings
./scripts/dev.sh test --area events -m 'not migration' -q
./scripts/dev.sh test --area-affected HEAD~1
./scripts/dev.sh test --area bookings --area-affected release/base

cd frontend
npm run test:area -- events
npm run test:area -- events bookings --maxWorkers=2
npm run test:area -- --list
```

The backend runner needs host Python and the existing Bash/Docker prerequisites. Frontend area runs need
Node 22+ and installed frontend dependencies, matching CI. No extra package is required.

Repeated explicit areas become `-m 'area_bookings or area_events'`. An existing `-m` expression is ANDed
with that selection. Tests can have several markers; pytest runs each selected case once. Without area flags,
the runner passes arguments through as before, including the existing default and `TEST_ENTRYPOINT` behavior.
Area flags require the pytest entrypoint.

`--area-affected REF` reads tracked changes against the given ref, including staged and unstaged changes. It
maps `backend/apps/<app>/...`, existing backend test files, and `frontend/src/features/<feature>/...` to areas.
It then follows `requires_modules` in both directions, transitively: changing `events` also selects
`event_reimbursements`; changing `mobile` reaches `member_accounts` and `membership`. Shared files, an unknown
app/feature, registry changes, or a deleted/unclassified test select the full suite. An empty diff starts no
infrastructure. Explicit areas are unioned with affected areas. Unknown area names or invalid refs fail before
the test infrastructure starts. New untracked files need an explicit area or a full run.

After collection, the backend prints selected **test-case** counts for every area. For a static file inventory:

```bash
./scripts/dev.sh test tests/test_areas.py::test_print_area_file_counts -s
```

Counts overlap intentionally. App imports give conservative coverage where several modules share one app.
For example, changes to `integrations` select all its channel areas. Selection still collects the suite before
pytest deselects cases; it saves test execution and does not isolate imports or database setup.

## Area names

Core areas are permanent; absence of a module switch is intentional.

| Area | Scope |
| --- | --- |
| `auth` | Authentication, MFA, staff identity, RBAC, API clients |
| `tenancy` | Tenant scoping, RLS, encryption, deployment separability |
| `inventory` | Stock availability, assets, folded repair/maintenance/procurement capabilities |
| `lending` | Request workflow, direct loans, evidence, QR scans and boxes |
| `audit` | Append-only audit history and attestation |
| `payments_ledger` | Debts, pricing, receipts, settlements and finance history |
| `data_export` | Tenant and member export |
| `backup` | Deployment/space archives and restore |
| `tenant_migration` | Portable capture, import and cutover |
| `platform` | Control plane, hosting, space controls and operational tooling |
| `api_contract` | OpenAPI, contract guards and test-area infrastructure |
| `frontend_shell` | Shared UI, routing, permissions, localization and public shell |
| `organizations` | Organization governance and delegated authority |
| `forms` | Shared form schemas and answer validation |

Every current registry key also has its own area:

| Registry areas | Purpose |
| --- | --- |
| `public_inventory`, `request_workflow`, `staff_admin`, `scanner`, `evidence_uploads`, `qr_management` | Structural core module keys; cannot be uninstalled |
| `guest_handover`, `bulk_import`, `containers`, `stock_transfers`, `stocktake`, `qr_print_batches`, `asset_units` | Optional inventory and handover surfaces |
| `machines`, `machine_service` | Machine management and service jobs, including the retired print queue |
| `events`, `event_reimbursements`, `bookings` | Events, event support and resource bookings |
| `membership`, `member_accounts`, `mobile`, `presence` | Community, account, device-session and presence surfaces |
| `notifications`, `email`, `telegram`, `sms`, `whatsapp`, `slack`, `mattermost`, `discord`, `webhook` | Inbox and delivery channels |
| `payments` | Optional online payment rail (`payments_rail` app); ledger remains core |
| `devices`, `shop`, `reports`, `analytics` | Device enrollment, shop, report exports and analytics |

`maintenance`, `procurement`, `warranty` and `printing` are not new module-area names. Their tests belong to
the owning inventory/machine/booking or machine-service areas. `backup` is a core area, not a revived module.

## CI

In GitHub Actions, open **Tests → Run workflow**, choose the branch and enter `events bookings` or
`events,bookings` in **areas**. A supplied value runs one job containing selected backend cases, the matching
cases in the separate tombstone deployment profile, and selected frontend tests. Backend migration cases are
included unless explicitly filtered locally. An empty tombstone selection is allowed; actual failures are not.
Shell/platform/API-contract selections also run the existing Node website/documentation contract suites.
Leaving **areas** empty runs the full suite.

### What runs on GitHub (decision 2385)

| Event | Runs |
| --- | --- |
| push to `dev`; pull request into `dev`; **draft** pull request into `main` | quick: affected tests and the always-run set |
| nightly, 02:00 IST | full, on `dev`; skipped when this repository's own run already passed `full suite` for that commit |
| pull request into `main` that is not a draft; any pull request marked ready for review; label `full-tests` (also when added); **Run workflow** without areas | full |

`schedule` and **Run workflow** are read from the default branch, so both start working only after `tests.yml`
is on `main` (the 1.0.0 merge). The label works before that; create the label `full-tests` once in the repository.

Every run ends with `tests result`, which fails when any job failed or was cancelled and says which mode ran and
why. A full run also has the job **`full suite`**: it passes only when every job ran and passed. **Before a merge
into `main`, look for a green `full suite` on the commit being merged.** A quick run has no check of that name.

**Quick runs.** The `plan` job (`scripts/ci/plan_tests.py`) picks the files with `scripts/affected_tests.py`, the
same selector as `dev.sh affected`. A push starts at the last push run whose `tests result` was green (so the changes
of a cancelled or failed run are tested again); a pull request starts at its merge base with the target. The affected backend files are split into
at most 8 parts of about 100; `scripts/ci/always_run.txt` (registry, route, tenancy, permission and contract
guards) is one more part; the web runs `vitest related` on the changed files plus the whole-tree guard tests and
the tests that read a changed backend file. A web change also selects the backend guards that read `frontend/`;
translations and templates select their own tests. The `node --test` documentation and serving contracts run in
every run, in their own job.

The run becomes a full run by itself when the base is missing or not an ancestor, when shared code or the test
setup changed (settings, requirements, Dockerfile, conftest, areas, lock, permission and tenancy modules, the
selector, the workflow), when a changed file is one no selection rule knows, or when more than 2000 test files are affected. A draft pull request into `main` is the
exception: it then runs only the always-run set (each push to `dev` has its own run), and its summary says that
the affected tests were not run. Open the release pull
request as a draft, and mark it ready when you want the full run.

**The test image** is built once per run into the GitHub Actions layer cache (`.github/actions/test-image`, keyed
on the Dockerfile, requirements and font scripts) and loaded by every part. When the cache misses or fails, the
part builds it as before. Release builds install their OS packages afresh and do not read this cache.

**A quick run does not cover:** the two heavy census files (role matrix D07, factory D02); migration-rewind tests
unless a migration or their own code changed; tombstone tests unless selected; tests that reach a change only
through two or more imports, a signal, a string lookup or a URL of another app's area; whole-suite effects such as
test order. The nightly and the pre-merge full run cover these.

## Add or change tests

1. Put backend tests in `backend/tests/<app>/` and frontend tests beside their component/service.
2. Use real app imports. Backend ownership unions path globs, app imports, literal module/capability keys and
   imported test helpers. Helpers are parsed with Python AST; collection does not execute them for tagging.
3. Parametrized switch/interconnection cases should carry their module or feature keys as parameters, including
   tuples/dictionaries for pairs. Collection adds all the corresponding markers, including feature parents.
4. For a new purpose-based test directory or a static tooling test, add an explicit path glob in `areas.py`.
   There is no catch-all owner for an unknown test file. `test_every_backend_test_file_has_an_area` checks the
   entire test tree even during a targeted run.
5. New registry keys automatically create backend areas. Register the matching marker in `backend/pytest.ini`,
   add its frontend directory mapping, and update this area list. Drift guards reject missing registrations.

## Switch and interconnection coverage

Keep primary workflow tests in their domain folders. Shared module combinations remain in `tests/modules/`;
they receive every area they exercise. Existing `test_switch_matrix_*`, `test_offstate_*`, family and flow-audit
suites remain in place, including their route, money, notification and retained-data scenarios.

The fast `tests/modules/test_area_gate_contracts.py` matrix adds exact 404/error-key contracts for every
optional module and live capability, off/on restoration, feature-to-module and feature-to-feature dependencies,
tenant-local switches and refusal to uninstall structural core keys. It uses unsaved Django models and no URL
crawl. `test_area_switch_retention.py` uses the real install/uninstall services for every optional key, with
persisted stock, a loan and an unclaimed ledger charge; it asserts identical retained rows and one capability
audit per change, including retries. These protect shared boundaries; they do not replace domain workflow tests.

For each changed flow, add on/off/on cases that assert its exact status and error code, persisted data retained,
and both sides of connected-module switches. Include relevant permission, tenancy, evidence, money, time,
retry/concurrency and external-failure conditions. A filename, marker or count alone is not proof of a condition.
Non-toggleable core areas need tests against the optional modules they consume, rather than artificial core
switches. Frontend area runs always include shared shell, gate, permission and component tests.
