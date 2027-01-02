---
title: Contributing
group: Project
order: 40
summary: How to set up a development stack, run the tests, follow the code conventions and get a change merged.
---

# Contributing

Thanks for helping. This page is the contribution guide. Local setup in full is in the repository's
`.github/DEVELOPMENT.md`.

## Set up

Fork and clone `https://github.com/SpaceWorks-Labs/SpaceWorks`. The easiest way to run everything is the
single development script, which runs the whole stack in Docker with live reload and nothing installed on
your host. A new checkout first needs encryption keys in the root `.env`; `.github/DEVELOPMENT.md` shows the one
command that makes them.

```bash
./scripts/dev.sh up --build       # backend, frontend, database, Redis, storage, worker
./scripts/dev.sh test             # isolated backend tests (default arguments: -q)
./scripts/dev.sh e2e              # Playwright browser tests against the running dev stack
```

The public catalogue is at `http://localhost:5000/m/makerspace`, and the API is at
`http://localhost:8000/api` with Swagger at `/docs/`, ReDoc at `/redoc/` and the schema at `/schema/`.

You need Docker and Bash; on Windows use WSL2 or Git Bash. On Linux and macOS you can also run the parts
directly, with the keys that needs: see `.github/DEVELOPMENT.md`.

## Tests

- Backend tests live in `backend/tests/<app>/`, written with pytest. Test external behaviour, not
  implementation.
- Each `dev.sh test` run provisions its own disposable PostgreSQL, Redis and object storage. Never run two
  pytest processes against one database.
- Frontend unit tests use Vitest; browser tests use Playwright.
- **Tests are committed and never deleted.** A test for something out of scope for a release is skipped, not
  removed. The only baseline is zero failures: any red test is a new regression.
- On pull requests into `main` or `dev`, and on pushes to `dev`, GitHub Actions runs the checks (frontend build
  and lint, backend checks, API contracts, repository rules) and the backend and frontend test suites. The
  browser tests run locally only. Run the tests for the area you changed before pushing:
  `./scripts/dev.sh affected`, or [by area](../TESTING-BY-AREA.md).

## Code conventions

- **Small files.** Aim for about 200 lines and never exceed about 300, with one responsibility per file. When a
  file outgrows that, split it into sibling modules and keep the original as a thin re-export. The rules check
  (`python scripts/ci/check_rules.py`) enforces this.
- **Document every API route in OpenAPI.** Each route needs a drf-spectacular entry with request and response
  schemas, authentication and error responses. An undocumented endpoint is incomplete. Regenerate
  `frontend/openapi-schema.json` and `frontend/src/generated/api.ts` when routes or models change.
- **Audit every state change.** Every state-changing endpoint records an audit entry through the audit
  service. Audit logs are append-only.
- **Scope every query to a makerspace** through the access-control module. Forgetting this is a cross-tenant
  leak, not just a bug.
- **One source of truth for transitions and quantities.** Request status changes only through the request
  workflow service, and stock counts only through the inventory availability module.
- **Evidence is immutable.** Evidence photo records and QR scan records are never edited or deleted.
- **Translate every user-facing string.** Mark text with Lingui's `t` macro in the frontend and Django's
  translation functions in the backend, and run the literal checks. See [Translating Space
  Works](../i18n.md).
- **Production quality.** Validate input at the boundary, handle outside-service failure explicitly, log in
  a structured way and return consistent typed errors. No placeholder authorization.
- **Chain migrations off the real latest migration** of the app, not the number someone quoted.

- **Public inventory shows no private data:** no storage locations, box IDs, QR codes, scan history, evidence,
  requester history or hidden counts.

## Recipes

Each recipe ends with the command that proves it.

### Add a module key

1. Add the module to `MODULES` in `backend/apps/makerspaces/module_registry_catalog.py`.
2. Gate its routes with `require_module` from `backend/apps/makerspaces/guards.py`, and its staff tabs in
   `frontend/src/features/staff/staffTabs.ts`.
3. Describe it in `docs/MODULES.md` in the same commit: what it adds, what happens without it and what a purge
   deletes.
4. Prove it: `./scripts/dev.sh test tests/modules`

### Add an endpoint

1. Write the view with an `@extend_schema` entry: request, response, authentication and error responses.
2. A public route needs an entry in `backend/apps/apiclients/scope_registry_routes.py`. Every route must be either
   registered or deliberately excluded.
3. A route that changes data needs a race case in `backend/tests/write_admission_census/`, and an audit entry.
4. Regenerate the schema, then the client types. The first command does not run on Windows itself, so use the running
   stack: `./scripts/dev.sh exec -T backend python manage.py spectacular --format openapi-json > frontend/openapi-schema.json`.
   On Linux without containers, run `python manage.py spectacular --format openapi-json --file ../frontend/openapi-schema.json`
   in `backend/`. Then run `npm run generate:api` in `frontend/`, which writes `frontend/src/generated/api.ts`.
5. Prove it: `./scripts/dev.sh test tests/test_apiclient_scope_registry.py tests/test_write_admission_race_census.py`

### Add a migration

1. Look at the app's `migrations/` folder and depend on its real latest file.
2. Put rules the database must keep (unique, check, trigger) in the migration, not only in the model.
3. Never edit a migration that has been released. Add a new one.
4. Prove it: `./scripts/dev.sh exec backend python manage.py makemigrations --check --dry-run`

### Add a model that holds personal or space data

1. Classify every model and field for export in `backend/apps/data_export/classification.py` and its siblings.
2. Decide what each link to an account becomes when the space moves
   (`backend/apps/data_export/references.py`).
3. Prove it: `./scripts/dev.sh test tests/data_export/test_registry_guards.py`

## Branches and pull requests

1. Start from the latest `dev` and make a branch such as `feature/<slug>` or `fix/<slug>`. Do not work
   directly on `dev` or `main`.
2. Use clear conventional commit subjects (`feat(inventory): ...`, `fix(printing): ...`, `docs: ...`), one line.
3. Keep each pull request to a single concern, and update the docs alongside the code.
4. Open the pull request against **`dev`**, describing what changed and why, and call out environment
   variables, migrations or manual steps.
5. Only the maintainer merges into `main`, which publishes a release. See [Release process](release-process.md).

## Licensing of contributions

No CLA is required. Your contribution is offered under AGPL-3.0-or-later, and you keep the copyright. See
[License](license.md). To report a security problem, follow the [security policy](security-policy.md) instead
of opening a public issue.
