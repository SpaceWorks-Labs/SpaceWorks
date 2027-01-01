# Self-Hosting Guide

This project is Docker-first for operators who do not want to build Django or Vite locally.

## Pinned curl install

The supported fresh-install path needs no Git clone:

```bash
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

The installer defaults to `/opt/spaceworks`; override it on the `sh` process with, for example,
`curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | SPACEWORKS_DIR="$HOME/SpaceWorks" sh`.
It resolves the latest published, non-draft, non-prerelease GitHub release built from `main`,
from `SPACEWORKS_REPOSITORY` (default `SpaceWorks-Labs/SpaceWorks`), downloads that release's deploy bundle (verified against its `SHA256SUMS`, and its cosign signature when `cosign` is installed), and pins the published backend/frontend images to its immutable version.
The accepted version format is `X.Y.Z-main.<run>.<12-hex sha>`; there is no release channel choice;
`--version` pins one published release (1.0.0 or newer) and an older one is refused over an existing
install (forward-only). Where new installs can run is in [Quick install](hosting/quick-install.md).
Before mutating the host it checks x86_64/aarch64 support, distribution/dependency handling, Docker,
10 GB of free disk (and warns below about 4 GB RAM), release availability, and existing state;
`--dry-run` runs those checks and prints the plan without changing anything. Options and the
troubleshooting table are in [Install and update](install-and-update.md#install-in-one-line). Linux dependency
installation supports apt, dnf/yum, pacman and zypper families identified from `/etc/os-release`.

Running the installer as a normal sudo-capable user keeps the install owned by that user, including
under `/opt/spaceworks`; sudo handles privileged host setup and directory creation where needed.
Running `curl ... | sudo bash` or `sudo bash install.sh` creates a root-owned install and uses root for
setup, updates and the version marker. The optional runner service runs as the install owner;
automatic deploys require Linux with systemd. Rerunning the installer or updater as a normal sudo user
against a root-owned install re-enters as root; it does not transfer ownership.
Host Python is optional unless installing the runner, which needs Python 3 for release verification. Setup runs database URL configuration in the pulled backend image; the Compose
wrapper also validates inside that image when host Python is missing or older than 3.10, using the
caller's UID and supplementary groups to preserve the same ownership checks.

If `.spaceworks-version` already exists, pasting the command again offers update, module changes, both,
or cancel; it never reruns first-instance setup. A non-empty install root without the marker is refused.
An update rerun downloads the latest main archive and runs its updater against the existing
installation. After the database backup it replaces the closed host runtime bundle (scripts, Compose
layers and edge configuration), keeps replaced files in `backups/host-config-*`, and
refreshes the Compose trust records. `.env`, database/object volumes and backups stay in place.

### Optional free profile (opt-in)

The installer deploys the **full-server** profile by default, and an unanswered or noninteractive run never
changes that. An interactive run lists `4) Free profile (opt-in)` under the existing Hosting model question; Enter
still selects option 1 and no other question changes. Noninteractive runs opt in only with `--profile free`
(on `install.sh` or `setup.sh`) or `SPACEWORKS_DEPLOYMENT_PROFILE=free`; no answers file is needed for it.

Choosing free writes a private `.env` from `deploy/cloud/free.env.example` with every secret generated the
same way as the full profile (`SECRET_KEY`, `FREE_TICK_SECRET`, the Fernet keys, `SPACEWORKS_DEPLOYMENT_ID`
and the continuity keys below), prints the free-tier notice and stops. It starts no service and claims no
host port. Malware scanning is off in this profile, and scheduled work runs only when an external cron calls
`POST /api/v1/internal/free/tick` with the `X-Cron-Secret` header. Fill in the external database, storage
and email values, then follow [docs/deploy/cloud-free.md](deploy/cloud-free.md). Rerunning keeps an existing
free `.env`; a directory that already holds a full installation is refused.

## Deployment questionnaire and confirmation

The pinned archive is first unpacked in temporary storage. Its shared questionnaire asks hosting model
(your own space or several at `/m/<slug>`, or a subdomain platform), whether to run the website here, HTTPS,
and bundled/external storage. It then asks the web address if needed,
organization name (its own question; it becomes the makerspace's owner), makerspace name/subdomain,
platform two-step sign-in, chosen providers, eight yes/no areas with immediate follow-up settings, a
derived edition, organization labels, quiet hours/digest defaults, staff MFA (only if platform MFA is on),
admin identity/password, optional Stripe credentials, the GitHub repository to follow, and
"Install a GitHub Actions runner on this server for automatic deploys? [y/N]" (default No).
Only Linux with systemd supports runner installation; other hosts skip it.
The curl installer asks the repository before downloading that repository's questionnaire. Every prompt displays its
default; required values and invalid combinations are asked again.

Every new makerspace created through the installer, staff console, API or `/control/` gets an owner
organization. The installer creates a new organization with the supplied name; the console and
`/control/` require either an existing active organization or a new name. API clients must supply exactly
one of `organization_id` or `organization_name` on creation. Existing ownerless makerspaces keep working
without a data migration; tenant import and `seed_e2e` are exceptions to this creation requirement.
Rerunning `setup_instance` preserves an existing owner and can assign one to an ownerless space.

One summary lists all answers (secrets hidden), services, DNS/proxy requirements and host actions, followed
by `Proceed? [Y/n]`. It shows whether the runner will be installed and explains:
"migrate builds the database tables. It runs once and stops. It's required."
"orchestration is a start-up safety check. It runs once and stops. It's required."
If requested, runner registration begins only after confirmation. No dependency
installation, Docker changes, install-directory creation, image pull or `.env` write occurs before yes. curl or wget and tar must already exist to read the questionnaire;
missing bootstrap utilities cause a read-only refusal with instructions. Ports are checked after the
answers: 80/443 for Caddy, 8080 for an existing proxy, 80 for plain HTTP, and 9000/9001 with bundled
storage (the hosting-other-spaces layer, key `saas`, keeps storage ports internal). Point DNS at the server before certificate issuance.
Wildcard tenant DNS is convenient, but certificates are issued individually for registered tenant hosts.

`bash setup.sh` from a fresh checkout asks the same questions first. A fetched install supplies a private
`.spaceworks-answers` file, mode 600, which setup reads without questions and removes after initial
configuration. Secrets travel through this file and container environment, never credential-bearing
command arguments. A failed run may retain the file privately for retry. `.env` remains mode 600.
Native Windows transports the confirmed answers through inherited process environment instead of a
file, because Git Bash cannot reliably represent POSIX mode 600 on NTFS.
Existing `.env` installations retain their topology; updates never repeat the deployment questionnaire.
Module-only reruns still use the live module selector without downloading a release.

Only the superadmin and operator-named makerspace are provisioned, along with configuration defaults.
Setup asks `Turn on two-step sign-in (authenticator app)? [Y/n]` before the area questions.
The provider prompt defaults to Google on Enter; use `none` for no provider, or a comma list of
`google,apple,github,clerk`. Provider keys are entered later in the platform console. Supabase Auth or Firebase Auth can
be added from the hybrid "Sign-in" question (public identifiers only; the provider starts switched off) -- see
[install and update](install-and-update.md#hybrid-setup-outside-database-redis-storage-and-email). All social/OIDC
and phone sign-in is member-only; staff/platform retain independent password doors. Native
staff additionally require MFA/attestation and fixed-tenant grants. The install choices are
read-only in `/control/`.
To change them later, use the host management command, which validates the complete proposed policy
and refuses to strand social-only users or superadmins:

```bash
scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py set_login_methods --mfa off --providers google,github
```

For non-interactive first setup, pass `SETUP_MFA_ENABLED=y|n` and
`SETUP_SOCIAL_PROVIDERS=google,apple,github,clerk` (or literal `none`) to `setup_instance` using `-e`.
These choices apply only on first creation of the platform login-methods row; later setup runs
preserve the operator's choices. The private answers file also preserves literal `none`.

Production setup never calls `seed_demo` or `seed_e2e`. The developer demo seeder refuses `DEBUG=False`
unless explicitly invoked with `--allow-production-demo`.

## API-only and external storage

Choose **API-only** (`--frontend api-only`) for a backend that serves mobile apps and integrations, or
to host React on Netlify or another service. These installs must use HTTPS
option 2 (automatic Caddy) or 3 (your own reverse proxy); plain HTTP is not offered. With a website
elsewhere, the installer sets CORS/CSRF origins and the makerspace's verified `frontend_domain` to the
first supplied site. With no website (blank answer), CORS/CSRF and `PUBLIC_APP_BASE_URL` are this
server's own origin and no frontend domain is recorded; emailed links (password resets, invitations)
then point at a host that answers only the API, so set `PUBLIC_APP_BASE_URL` in `.env` to the website or
app-link domain that should open them and restart the services. The staff console is the React website:
without one, use a hosted website pointed at this API, or `/control/` for superadmin work. Additional origins are public origins; the first is the staff site. A shared multi-tenant staff site
is registered in `PLATFORM_STAFF_ORIGINS`. Set the external frontend's `VITE_API_URL` to
`https://<server-domain>/api` (for a platform, the apex or first tenant API subdomain works).

`SPACEWORKS_RUN_FRONTEND=no` adds `docker/compose.api-only.yml`: the website is behind an inactive
profile and nginx `api-edge` exposes API, docs/static and live-event routes, while internal routes stay private.
`/control/` is reachable only through the Caddy edge (automatic HTTPS) when you opt in; see
[Reaching the control plane](#reaching-the-control-plane). Automatic HTTPS adds `compose.api-only-edge.yml`, moves the public listener to
Caddy on 80/443, and removes its website dependency. With an existing reverse proxy, nginx binds only
`127.0.0.1:8080`; forward the public API domain there, preserving Host, client forwarding and
`X-Forwarded-Proto: https`. A normal local website behind an existing proxy uses the same loopback port.

For bundled Silo with HTTPS, point `files.<server-domain>` (or `files.<platform-domain>`) to the server.
Caddy serves this hostname automatically. With your own proxy, forward it to `127.0.0.1:9000`.
The Silo console stays at loopback 9001. With your own proxy, allow at least `128m` uploads on
`files.<domain>` (printing accepts up to 100 MiB; evidence and documents 10 MiB).

Choose **External S3-compatible buckets** to set both backend/browser endpoint URLs, region, private
evidence bucket, public-image bucket, credentials, public image base URL and presign method.
`SPACEWORKS_STORAGE=external` adds `docker/compose.external-storage.yml`: `minio` and `createbuckets`
have inactive profiles, and backend/candidate dependencies no longer start them. All app
processes inherit external credentials through the base environment anchor. Provision private evidence
access, public image reads, bucket versioning and browser-origin CORS in the provider dashboard;
the installer never changes remote bucket policies. HTTPS sites require HTTPS storage/image URLs.
These overlays need Docker Compose 2.24.4 or newer (`!override` and `!reset`).

The primary layer (`none`, `tls`, `saas`) persists in `.spaceworks-layer`; frontend/storage
selectors persist in `.env`. The wrapper appends those overlays and validates the matching hashed
`compose-topology[-<layer>][-api-only][-external-storage].json` record. Source builds retain the selected
TLS or hosting-other-spaces (`saas`) layer. Updates exclude the website from their image list when disabled; failed-update rollback,
explicit snapshot rollback and restore all reuse the same wrapper/topology. The live-event process is
included in image updates and writer fencing. Never activate `website-disabled` or `storage-disabled`
profiles manually on a deployment that selected those services off.

## Custom domain with your own nginx

Choose HTTPS **option 3** if you already run a reverse proxy. Setup writes
`spaceworks-proxy.nginx.conf` in the install directory before it tests the public API and storage
endpoints. Install the configuration and manage certificates yourself. nginx must already be
running with the Certbot nginx plugin installed. If a probe fails while the proxy is being set up,
enable the proxy and rerun the same source setup command. If you used the release installer,
rerun it with `--resume` and set `SPACEWORKS_VERSION` in its environment to the tag printed by
setup. Setup reuses your saved answers.

The generated configuration redirects HTTP to HTTPS and forwards `<domain>` to `127.0.0.1:8080`.
It keeps `/api/v1/live/` SSE streams unbuffered and keeps calendar subscription `.ics` URLs out of
access and error logs because those URLs are bearer credentials. With bundled storage only, it also
forwards `files.<domain>` to `127.0.0.1:9000`, preserving the Host header for presigned uploads.
A request to the app is at most 1 MiB. Only the upload routes (card photo batches, space moves, spreadsheet imports,
page and notice pictures, space packs, and the server admin for a signed-in superadmin) take up to 10 MiB, and they
check the sign-in and the right before they read the upload. The app, the generated configuration, the bundled
website, the API-only edge and Caddy all refuse more than 10 MiB. A slow sender is held off like this:

- **nginx** takes in a whole body (on disk) before passing it on and drops a sender that pauses for 30 seconds; it has no
  limit on the total time. The generated configuration also allows 100 requests in flight per client address.
- **Caddy** holds the first 1 MiB of a body in memory, so an ordinary request reaches the app only when it is complete.
  A body may take up to 1 hour there, because uploads to storage share the same port. It has no limit per address.

Two limits remain with Caddy. A signed-in person with upload rights who stalls a large upload on purpose keeps one of
the app's 3 workers until the app's own 60 second timeout, and an honest upload over 1 MiB has to arrive within those
60 seconds. About 200 slow connections at once, signed in or not, would use up Caddy's 256 MB and restart it. Use a
proxy or a CDN that limits connections in front if this matters to you.

Larger files go in several requests (card photos, space move archives) or straight to storage through a presigned URL
(`files.<domain>` allows those). A space move archive is sent from the move screen in 8 MiB parts into the
`tenant-imports` folder of the operations directory (`/var/lib/spaceworks/ops` by default; on a managed host,
the temporary directory), which needs free space for the whole archive, up to 20 GiB, plus room to unpack it.

1. Point DNS A/AAAA for `<domain>` at this server, plus `files.<domain>` with bundled storage.
2. Obtain the certificate (include the second `-d` only with bundled storage):

   ```bash
   sudo certbot certonly --nginx --cert-name <domain> -d <domain> [-d files.<domain>]
   ```

3. Copy the generated file, replacing `<install-dir>` with your installation directory:

   ```bash
   sudo cp "<install-dir>/spaceworks-proxy.nginx.conf" /etc/nginx/conf.d/spaceworks.conf
   ```

   Debian sites-available users may install and enable the file there instead.
4. Test and reload nginx:

   ```bash
   sudo nginx -t && sudo systemctl reload nginx
   ```

5. Open `https://<domain>/api/v1/health/` to check.

Automatic HTTPS (**option 2**, built-in Caddy) handles these routes and certificates for you.

## Production Compose

Use the production Compose file when deploying published images:

```bash
cp .env.example .env
# Fill the required values, then provision the root-owned pointer/key/config state once.
bash scripts/init-host-orchestration.sh
scripts/spaceworks-compose.sh bundled up -d
```

Set these values before first boot:

```env
POSTGRES_PASSWORD=replace-with-a-strong-password
POSTGRES_APP_PASSWORD=replace-with-a-different-strong-password
SECRET_KEY=replace-with-a-long-random-secret
ALLOWED_HOSTS=inventory.example.org
CORS_ALLOWED_ORIGINS=https://inventory.example.org
MINIO_ROOT_USER=replace-with-a-random-access-key
MINIO_ROOT_PASSWORD=replace-with-a-long-random-secret
AWS_S3_PUBLIC_ENDPOINT_URL=https://files.inventory.example.org
MINIO_CORS_ALLOWED_ORIGINS=https://inventory.example.org
MAKERSPACE_IMAGE_TAG=latest
```

Optional image overrides:

```env
MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-backend
MAKERSPACE_FRONTEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-frontend
```

### Build from source (explicit opt-in)

Release images are published to GHCR and `setup.sh` pulls them by default. A developer with a full
source tree can explicitly build locally:

```bash
bash setup.sh --build
```

The backend image is built on Ubuntu 24.04 LTS by default. A source build can pick another base with the
`BASE_OS` build argument: `debian-trixie` (Debian stable) or `debian-forky` (Debian testing, zero known
findings but a moving target). For example:

```bash
docker compose -f docker-compose.prod.yml -f docker/compose.build.yml build   --build-arg BASE_OS=debian-forky backend
```

The published release image uses the default. The trade-offs and how to verify a forky build are in
[backend-image-cve-notes-0.12.0.md](security/backend-image-cve-notes-0.12.0.md#0b-building-with-zero-known-findings-optional).

For a guided first run that generates secrets, the atomic pointer and `.env`, use the curl installer or
`setup.sh` at the repo root (see [setup-for-makerspaces.md](setup-for-makerspaces.md)).

Older installs that already run natively on Windows can still be updated. What works there, and what does not, is in
the [Windows support boundary](install-and-update.md#windows-support-boundary).

> The frontend container's nginx proxies `/api/`, `/static/`, and the docs routes to the backend.
> The **single published port (80)** serves the public app, the React staff console at `/admin`,
> and Swagger. The Django control plane is mounted at `/control/` on the backend and is **server-only by
> default**: the public port answers 404 for it unless you opt in — see
> [Reaching the control plane](#reaching-the-control-plane).

## First Run

Create the first superadmin and makerspace:

```bash
scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py setup_instance \
  --username admin \
  --email admin@example.org \
  --password "replace-with-a-strong-password" \
  --makerspace-name "My Makerspace"
```

The command is idempotent. It creates missing records and upgrades the named user to a superadmin if needed.

A fresh install sends notifications from the start: the first `migrate` runs against an empty database, so
integrations migration `0046_fresh_install_sending` opens the notification cutover gate. The install has to
be empty for this: no makerspace, no account other than a single bootstrap superuser, and no notification
history. Anything else stays held (see [Updating](#updating)).

## Health Checks

Backend:

```text
GET /api/v1/health/
GET /api/v1/health/readiness/
```

The Compose files include health checks for Postgres, backend readiness, and frontend HTTP serving.

## Scheduled Jobs

Return reminder emails are sent by a management command. The bundled Compose profiles run it through the
role-aware image entrypoint. An external cron, systemd timer, Windows Task Scheduler, or provider scheduler
must additionally be disabled by its control plane unless the host restore marker is `normal` or
`acknowledged-normal` (or it must call the same host gate); otherwise that topology is refused because it
can retain credentials and bypass the
container marker. Once that fence is configured, schedule it every 15-60 minutes:

```bash
scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py send_return_reminders
```

The command is idempotent. It only sends reminders for issued or partially returned requests whose `return_due_at` is in the past and whose reminder has not already been sent. Requests returned before the due time are skipped.

## Updating

Production deploys run locally on the server, either from the release workflow's optional GitHub
Actions runner job or as the install owner:

```bash
bash scripts/update.sh --force
# Optional: deploy this exact published main release, never a draft or prerelease.
bash scripts/update.sh --force --version 1.0.0-main.42.a1b2c3d4e5f6
```

Without `--version`, the updater selects the newest published main release of `SPACEWORKS_REPOSITORY`.
A pinned version must match `X.Y.Z-main.<run>.<12-hex sha>` and exist as a published, non-draft,
non-prerelease release in that repository; unavailable or invalid versions refuse deployment.

An existing deployment that upgrades into the notification cutover stays in receipt-only mode, with sending
disabled, until you finish the [reconciliation rollout](notification-reconciliation-rollout.md) and run
`bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py notification_cutover activate`. `notification_cutover status` shows the current state.

### Install the runner and enable deploys

The installer asks whether to install a runner, default **No**, because GitHub configuration is also
required. Linux with systemd is supported. After confirmation, it asks silently for the short-lived
registration token from **GitHub repository Settings -> Actions -> Runners -> New self-hosted runner**.
The token is never echoed, persisted or passed in command-line arguments. The helper downloads the latest
`actions/runner` release for x64 or arm64 and verifies its SHA-256 against that release's published checksum
before extracting anything. Missing checksums and mismatches refuse installation.

The runner lives in `/opt/spaceworks-runner` by default, owned by the install owner, with label
`spaceworks-prod` and name `<hostname>-spaceworks`. Its `.env` sets `SPACEWORKS_DIR` to the installation;
the deploy job defaults to `/opt/spaceworks` if absent. The systemd service runs as the install owner,
who needs the same Docker access as manual updates (docker group or root).

After registration complete these GitHub steps:

1. **Settings -> Secrets and variables -> Actions -> Variables -> New repository variable**:
   set `SPACEWORKS_DEPLOY` to `true`.
2. **Settings -> Actions -> General -> Fork pull request workflows**:
   select **Require approval for all external contributors**.
3. **Settings -> Actions -> Runners**: confirm the runner is **Idle** with label `spaceworks-prod`.
4. For an organization, put it in a runner group restricted to this repository and, if the plan allows,
   to `.github/workflows/release.yml` on `refs/heads/main`.

The release workflow's final `deploy` job waits for published images and the visible GitHub release,
requires both `main` and `SPACEWORKS_DEPLOY=true`, uses the `production` environment, and serializes
deploys without cancelling an active one. Repositories without the variable never queue a runner job.
It runs the installed `scripts/update.sh --force --no-module-changes --version "$VERSION"`; it does not
check out source. You may add production environment protection rules later.

Existing-install menu updates do not register the runner again. Install or deliberately replace it with
`bash scripts/install-runner.sh`. Remove it with `bash scripts/install-runner.sh --remove`; this asks
silently for a short-lived removal token from GitHub and uninstalls its service and registration.
Before enabling a runner on an existing server, stop and uninstall any previous custom deployment
services and cron jobs. Updating the repository does not uninstall host-managed services. The updater
removes obsolete Compose containers when it replaces the application.

### SECURITY

This repository is public. [GitHub's security guidance](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners)
recommends self-hosted runners only for private repositories because
a fork's pull request can modify workflows to target your runner. A runner with Docker access has
effectively root control of the production server. Enabling the deploy variable alone does not protect
against a modified pull request workflow.

Required mitigations:

- Require approval for **all external contributors'** workflow runs, including returning contributors.
  Review workflow changes before approving a run.
- Register the runner to this repository only. For an organization, restrict its runner group to this
  repository and, where available, to `release.yml` on `refs/heads/main`.
- Never add the self-hosted label to any `pull_request`-triggered workflow. Other workflows, including
  `security-audit.yml`, stay on GitHub-hosted runners.
- Keep the deploy job free of `actions/checkout` and third-party actions. It runs only the installed
  updater, has empty GitHub token permissions, and receives its version through environment variables.
- Keep the runner updated; it auto-updates by default. Do not disable automatic updates.

The updater holds the portable update lock (and shared host operation lock where `flock` is available),
creates a PostgreSQL dump in `backups/pre-update-<timestamp>.sql.gz`, pulls the pinned images, then runs
Compose `up -d`: orchestration-init, migrate and orchestration-ready gate the application startup.
After readiness succeeds it writes `.spaceworks-version` and removes successfully finished run-once
containers. Failed jobs remain available for inspection. Database dumps are retained for 14 days and
contain rows, not uploaded object bytes; keep separate object-storage backups.

The updater stops the web, worker, beat and live services before `migrate` and starts them afterwards. A
migration that deadlocks is rolled back and can be run again.

A failed update never starts the old release on a changed database. If it failed before any migration ran,
the updater puts the old server files back, starts the previous release and restores the version marker.
If a migration had already run, the site stays closed and the updater prints the one command that continues
the update. **Forward database migrations remain applied**; the SQL backup is retained and is never restored
automatically. If something fails, leave the failed containers for inspection and recover
in a maintenance window using the database backup and previous image tag. See
[Database recovery after an update](update-recovery.md).

### Following your fork

Self-hosters follow their own fork's release workflow and register their own runner. Set
`SPACEWORKS_REPOSITORY=YourOwner/YourFork` during install (environment or questionnaire); it is persisted
in `.env`. Only a strict GitHub `owner/repo` value is accepted. The install source and release checks
follow that value. By default images come from
`ghcr.io/yourowner/spaceworks-backend` and `ghcr.io/yourowner/spaceworks-frontend`, using the lower-cased
repository owner. `MAKERSPACE_BACKEND_IMAGE` and `MAKERSPACE_FRONTEND_IMAGE` override those image names.
The fork's own release workflow must have run at least once so those images and a main release exist.
Register the runner in that fork and set the fork's own `SPACEWORKS_DEPLOY=true` repository variable;
apply all the security settings above. No upstream runner or setting is shared with forks.

The upstream GitHub org was renamed from `SpaceWorks-HQ` to `SpaceWorks-Labs`,
and its images moved from `ghcr.io/spaceworks-hq/*` to `ghcr.io/spaceworks-labs/*`. An existing install
needs no manual step: every script uses the new name from the start. The next update, setup or
`apply-settings.sh` also saves it in `.env`, in place of `SPACEWORKS_REPOSITORY=SpaceWorks-HQ/...` or a
`ghcr.io/spaceworks-hq/...` image value, and prints a `NOTICE:` line. Any other owner, including a fork, is left as it is.

For example:

```bash
curl -fsSL https://github.com/YourOwner/YourFork/releases/latest/download/install.sh | \
  SPACEWORKS_REPOSITORY=YourOwner/YourFork sh
```

### Module changes

When run in a terminal, the updater can review the live area menu after the release is healthy.
Automatic deployments use `--no-module-changes`. Explicit operator forms are:

```bash
bash scripts/update.sh --force --modules
bash scripts/update.sh --force --no-module-changes
bash scripts/update.sh --modules-only --makerspace my-space
bash scripts/update.sh --all-modules --without=printing,payments \
  --makerspace my-space --confirm-removals
bash scripts/update.sh --all-modules --all-makerspaces
```

With several makerspaces select `--makerspace <slug>` or explicitly use `--all-makerspaces`.
Turning areas off retains their rows; setup and update never invoke the destructive purge command.
Inventory off keeps the six core modules and disables `loans.enabled`.
See [the area mapping](MODULES.md#areas-used-by-setup) and
[all questions and defaults](setup-for-makerspaces.md#area-follow-up-questions).
Use `--areas=events,reports` to select an exact area set; `--confirm-removals` acknowledges
retained-data uninstalls. Existing automation flags continue to work. Area application reads
JSON from stdin (`manage.py apply_setup_areas --answers-json -`), validates its settings,
and writes an audit for each change. Already matching answers are safe to apply again.
Native Windows Git Bash uses the crash-recoverable PID/timestamp directory lock when `flock` is absent.
A live or unreadable owner is never discarded automatically; use `--override-lock` only after checking
no update is active. Backup restore supervisors require Linux/WSL2 host trust and locking semantics.

## Publishing new images (maintainers)

Every push to `main` runs `release.yml`, publishes matching backend and frontend images, and creates a
GitHub Release titled `SpaceWorks X.Y.Z` using the version series from `VERSION`.
Its tag identifies the exact build used by the updater. When both images succeed for the current branch
head, the workflow promotes them to the rolling `:X.Y`, `:main`, and `:latest` tags, then prunes older GHCR
image versions. GitHub releases and their tags remain permanently available.
The current and immediately previous builds remain available so a failed deployment can roll its
application containers back automatically.

The root **`VERSION`** file selects the semantic release series. Edit it (for example, to `1.0.0`) only
when starting a new series; the workflow adds the run number and commit SHA to every release automatically.

The `spaceworks-backend` / `spaceworks-frontend` GHCR packages must be set to **Public** (org → Packages)
so operators can `docker compose pull` without authenticating.

## HTTPS & security hardening

TLS-dependent settings are **env-gated, not `DEBUG`-gated**. Plain HTTP setup is restricted to
`localhost` or `127.0.0.1` and binds website and bundled storage ports to loopback. LAN addresses
and other hostnames require HTTPS through automatic Caddy or your own trusted reverse proxy.
Setup writes `AUTH_COOKIE_SECURE=false` and `AUTH_COOKIE_SAMESITE=Lax` only for the loopback
trial; HTTPS deployments use secure cookies with `SameSite=None`. The default frontend nginx does **not** trust inbound `X-Forwarded-Proto`; it forwards only
its own scheme to Django.

For a real domain with automatic TLS, use the Caddy overlay:

```env
PUBLIC_DOMAIN=inventory.example.org
CSRF_TRUSTED_ORIGINS=https://inventory.example.org
AWS_S3_PUBLIC_ENDPOINT_URL=https://files.inventory.example.org
MINIO_CORS_ALLOWED_ORIGINS=https://inventory.example.org
```

```bash
SPACEWORKS_COMPOSE_LAYER=tls scripts/spaceworks-compose.sh bundled --profile tls up -d
```

The overlay enables `ENABLE_HTTPS=true` and `TRUST_X_FORWARDED_PROTO=true` for the backend. Caddy is
then the trusted TLS boundary: `/api`, `/static`, and docs paths go directly to Django with
`X-Forwarded-Proto: https`, while the React app goes to the frontend container. Keep any direct
backend/frontend HTTP ports private when the TLS overlay is active.



Always-on protections (any transport): `django-axes` locks out brute-force admin logins
(`AXES_FAILURE_LIMIT`, keyed by ip+username), a scoped throttle limits the JWT login endpoint, the
public submit endpoint has its own anti-spam throttle + a honeypot, and a Content-Security-Policy is
sent on every response. The Django control plane at `/control/` is restricted to active
superusers only and is server-only by default: the public port answers 404 unless you opt in (next section).

Secrets (`SECRET_KEY`, `API_CLIENT_ENC_KEY`, makerspace Telegram bot tokens, makerspace SMTP
passwords) live only in the backend. `API_CLIENT_ENC_KEY` is the Fernet key that encrypts the
per-makerspace integration secrets at rest — **back it up and do not rotate it casually**, or
previously stored tokens/passwords can no longer be decrypted.

## Reaching the control plane

The Django control plane (`/control/`, with its MFA step at `/mfa/control/` and its re-authentication
step at `/mfa/reauth/`) is the superadmin's **server-side power tool and fallback**. Day-to-day platform
work happens in the **web superadmin console** (`/admin` → Platform), which offers every operation the
control plane has except the few that need the server by design: platform and server backup key rotation
(and the platform-wide re-encryption that follows it), whole-platform restore, recovery commands (row-level
security sync, sign-in lockout resets), and repair of plumbing rows no workflow owns. Platform SMS, push,
WhatsApp and app-attestation credentials are entered under **Platform settings → Messaging & apps** (secrets
are write-only: the page only says whether each is set and when it last changed; SMS has a "Send test",
push and WhatsApp a "Check credentials"); mobile app identities under **Platform settings → Mobile apps**;
a space's key rotation, its archives on a retired backup key and its capability-data purge from that
space's card under **Platform → Spaces → Manage → Keys / Capability data** (each one typed back, then a
fresh sign-in). The control plane's home page lists what needs attention and
says, for each item, where the web console handles it.

**By default the control plane is server-only** (`CONTROL_PLANE_PROXY=false`). It answers only:

- on the server itself (a loopback request with no proxy in between), or
- through the **SSH tunnel** listener below.

In the Docker install, "the server itself" means inside the backend container: the backend publishes no
port, and a browser on the host reaches it through the website proxy or Docker's port forwarding, which
Django does not count as loopback. So with the installer's defaults (website route off, no tunnel port)
`/control/` is off altogether, and the web superadmin console covers day-to-day platform work. To keep a
way in, set `CONTROL_PLANE_TUNNEL_PORT` (automatic HTTPS only) or, on plain HTTP or your own proxy, opt in
to the website route below.

Everywhere else, including the website's own address, `/control/` answers **404**: no login page, no hint
that a console exists. Django enforces this itself as well as the proxies, so a misrouted proxy or an
exposed backend port does not open it either. Superadmin-only access, MFA, re-authentication and the
django-axes lockout apply behind this, unchanged.

| Setting | Default | What it does |
| --- | --- | --- |
| `CONTROL_PLANE_TUNNEL_PORT` | empty (off) | Automatic HTTPS only: a `127.0.0.1`-only HTTPS port that serves nothing but the control plane, for an SSH tunnel. The recommended way in. |
| `CONTROL_PLANE_PROXY` | `false` | `true` also serves `/control/` on the site's own address through the bundled proxy (Caddy with automatic HTTPS, or the website nginx). Opt-in; see "Through the website" below. |
| `CONTROL_PLANE_ALLOW_CIDRS` | empty (anyone) | With `CONTROL_PLANE_PROXY=true` only: space-separated addresses/CIDRs, e.g. `203.0.113.7 10.8.0.0/16`. Everyone else gets 403. |

A plain SSH tunnel to the backend container does not work once HTTPS is on: the backend publishes no port,
and Django answers a plain-HTTP request with a redirect to `https://localhost:8000/…`, where nothing
listens for TLS. Use the tunnel listener instead.

**SSH tunnel (`CONTROL_PLANE_TUNNEL_PORT`, automatic HTTPS only), recommended.** Caddy listens on
`127.0.0.1:<port>` of the server with its own internal certificate and serves only the control plane, so
nothing is reachable from the network. It needs Docker Engine 28 or newer (older engines let neighbouring
hosts reach `127.0.0.1`-published ports); the wrapper refuses to start it otherwise. From your computer:

```bash
ssh -N -L 8443:127.0.0.1:<port> you@your-server
```

Then open `https://localhost:8443/control/` and accept the certificate warning once (or trust Caddy's root,
`/data/caddy/pki/authorities/local/root.crt` in the `caddy_data` volume). Use `localhost`, not
`127.0.0.1`: the certificate and `ALLOWED_HOSTS` (setup writes `localhost`) are for that name. Real TLS end to
end means Secure cookies, the HTTPS redirect and CSRF behave exactly as on the public domain; Caddy strips
`Strict-Transport-Security` here so your browser does not pin `localhost` to HTTPS. TLS ends at Caddy; the hop
to Django is plain HTTP on the private Compose network. The tunnel site marks its requests with an internal
header (`X-SpaceWorks-Control-Tunnel`) that Django believes only while the tunnel overlay is selected and
only from a private Compose-network peer; the public sites never forward it. **If you put your own reverse
proxy in front of the backend, strip `X-SpaceWorks-Control-Tunnel` from client requests there.**

`setup.sh` asks about these settings on a fresh install. On an existing install, rerun the one-line installer
and choose **6) Turn web access to the control panel (/control/) on or off**, or run `bash scripts/control-plane-settings.sh`
in the install directory. It shows the current values, asks the same questions, then runs:

```bash
bash scripts/apply-settings.sh --control-plane on|off [--allow-cidrs "..."] [--tunnel-port N]
```

This saves a timestamped copy in `backups/` and edits `.env` under the update lock. On failure it restores
the saved `.env`. If applying had started, it also refreshes the topology records and restarts the services.
If rollback cannot finish, it prints the saved copy's path and the manual recovery steps. The script keeps
the five newest settings backups in `backups/` with permissions set to `0600`.

As an advanced alternative, save a private copy of `.env`
(`install -m 600 .env .env.before-control-plane`), edit the values,
then apply them without changing the release:

```bash
bash scripts/apply-settings.sh
```

It takes the update lock, checks that every running container still matches its local image (it never pulls
or changes the version), refreshes the Compose trust records, restarts what changed and probes the result. Run
it from Linux or WSL2 (it needs `flock`). After a failed manual edit, restore `.env.before-control-plane` and
run it again; the database is not touched. Updates keep these settings, because `.env` is preserved — but
apply an edited `.env` with this script before the next update, or the updater refuses the changed file.
To change a key, read [Rotate encryption and secret keys](how-to/rotate-keys.md) first. The passwords of the bundled
database, file storage (MinIO root) and Redis have no change tool yet. Do not change the database password in `.env` alone:
PostgreSQL keeps the old one, and the app can no longer reach it.

**Through the website (`CONTROL_PLANE_PROXY=true`, opt-in).** Open `https://<your-domain>/control/`. Nothing
extra is needed for DNS, certificates, `ALLOWED_HOSTS` or `CSRF_TRUSTED_ORIGINS`: it is the same host. Set
`CONTROL_PLANE_ALLOW_CIDRS` to your own address or VPN range wherever you can. The allowlist uses the address
the proxy itself sees, so:

- it works with automatic HTTPS (Caddy) and with the plain-HTTP website on a published port;
- behind your own reverse proxy every client looks like that proxy, so leave it empty and restrict
  `/control/`, `/mfa/control/` and `/mfa/reauth/` in your proxy instead;
- Docker's userland proxy (for example IPv6 clients on hosts without ip6tables) makes every client look like
  the bridge gateway. Allowing a proxy, bridge or gateway address admits everyone behind it.

Know what you are exposing: superadmin sign-in is protected by django-axes lockout, and by a TOTP challenge
when the superadmin has enrolled an authenticator or platform policy requires one — an unenrolled
superadmin's password alone signs in. `/control/` also shares an origin with the website, so a script bug in
the website could act on an open control-plane session. Prefer the tunnel; if you keep this route, enrol MFA
and use the allowlist. Plain HTTP is for loopback trials on this computer only. Use HTTPS for LAN access,
including the control plane; authentication cookies and browser security depend on a secure origin.
API-only installs support this route only with automatic HTTPS. Installs that already use this route keep it
on update; nothing switches it off for you.

**Development stack.** `docker-compose.dev.yml` sets `CONTROL_PLANE_PROXY=true` for the backend, because
Docker Desktop hands the container the bridge gateway rather than a loopback address; `/control/` stays on
`http://localhost:8000/control/` there.

## Operating your spaces (superadmin controls)

Everything below is in the web superadmin console under **Platform → Spaces** (each action asks you to
confirm your identity and is audited); `/control/` → Makerspaces offers the same actions as a fallback.

| Need | Do this | What people see |
|---|---|---|
| Stop a space for now (abuse, dispute, unpaid) | **Suspend** with a reason | Staff and members get "This space is paused"; public pages go offline; scheduled jobs and outgoing messages stop. Its records are kept; only a few kinds of short-lived data still expire ([What is deleted by age while a space is paused](privacy-account-deletion.md#what-is-deleted-by-age-while-a-space-is-paused)). Payments already made still settle. **Unblock** restores everything. |
| Freeze changes but keep it readable | **Make read-only** with a reason | A banner explains it; everyone can still view and export, nothing new can be created. **Lift read-only** to end it. |
| The Space Manager is leaving | **Transfer ownership** to the new manager's email | The new person becomes Space Manager at once if they already belong to the space (otherwise they get an invitation); the old manager stays as staff with the roles you pick, is revoked, or stays a co-manager. |
| Close a space down | **Schedule archive & purge** (date + grace period, 90 days by default) | Space Managers get reminder emails before archiving and 30, 7 and 1 days before deletion. **Cancel schedule** stops it at any time before it runs. |
| Tell space teams something | **Announcements** | A banner in every chosen space's staff console (optionally members too) between the start and end, plus an optional email to Space Managers. |
| See how a space is doing | **Health** | State, usage against the limits, last activity, last backup and drill, blocked accounts, open problems, modules on. |

Before purging, export what anyone may need: the purge is permanent. Suspension and read-only also
apply on a single-space self-host. Onboarding requests, plans and per-space limits appear only after
you switch on **Hosting other makerspaces** (next section).

## Plans and hosting other makerspaces (optional)

Space Works has one deployment mode: you run it yourself. If you also want to run spaces for other
people (a regional network, a university, a hosting business), switch on **Hosting other makerspaces**.
It is a setting on a normal install, not a different product. Nothing below is required to run a space.

**Turn it on.** Sign in as superadmin and open **Platform → Spaces → Hosting other makerspaces**. The
switch is off by default and every action is audited (`managed_hosting.hosting_switch_changed`).
Switching it off hides everything described here and deletes nothing: plans, invoices, requests,
overrides and rate settings stay in the database and reappear when you switch it back on.

What the switch turns on:

| Feature | What it gives you |
| --- | --- |
| Host-your-makerspace requests | A public form on the platform landing page, plus invitations from an existing space or organization. Applicants confirm their email before a request reaches review. |
| Plans and fair-use limits | Plan tiers (limits, optional trial, optional recorded invoices) and per-space limits with current usage. |
| Stripe Connect | Hosting-only: new Connect onboarding and new Connect charges need the switch. A configured Connect platform still settles, refunds and expires charges already raised when the switch is off. |
| Platform subdomains | `<name>.your-domain` for a space, when a platform domain is set (below). |

### Legacy names

Older installs and cloud recipes use these names. They still work and map to the setting above.

| Name | Meaning |
| --- | --- |
| `MANAGED_PLANS_ENABLED` | Optional override. Unset: the console switch decides. `true` or `false` forces it and locks the switch. |
| `MANAGED_BILLING_ONLINE_ENABLED` | Lets Space Managers pay hosting invoices online (needs the platform's own Stripe or Razorpay keys in **Billing settings**). |
| `PLATFORM_DOMAIN_SUFFIX` | The domain your spaces live under, for example `space-works.tech`. Needed only for subdomains, custom-domain DNS checks and the built-in default limits. |
| `docker-compose.managed*.yml`, `render.managed.yaml`, `SPACEWORKS_DEPLOYMENT_MODE=managed` | Presets for provider-run clouds where the provider owns the database and storage. They are packaging, not a separate product. |

### Architecture

One application stack serves every space. There is no database per space: every row is scoped to a
makerspace and every query goes through the same role checks. Spaces are reached at
`/m/<slug>`, at a platform subdomain, or at a verified custom domain. A browser staff session is
bound to its own domain, so a space's domain cannot mint another space's session.
Plan for one failure and capacity boundary on a single server: scale up first, and move to a managed
database and object storage before adding application nodes.

### Wildcard DNS and TLS

For platform subdomains, point your domain at the server. On Cloudflare:

| Type | Name | Target | Proxy |
| --- | --- | --- | --- |
| A | `space-works.tech` | server IP | Proxied |
| A | `origin.space-works.tech` | server IP | DNS only |
| CNAME | `files.space-works.tech` | `space-works.tech` | Proxied |
| A | `*.space-works.tech` | server IP | Proxied |

Use **Full (strict)** SSL and a Cloudflare Origin CA certificate for the apex and the wildcard, saved as
`deploy/certs/spaceworks.crt` and `deploy/certs/spaceworks.key` (never commit them). `origin.` must be
DNS only so tenant custom domains that CNAME to it reach Caddy with their own hostname for on-demand TLS.
Set `PLATFORM_DOMAIN_SUFFIX`, `PLATFORM_ORIGIN_HOST=origin.space-works.tech`, `BEHIND_TRUSTED_PROXY=true`
and start the layered stack:

```bash
SPACEWORKS_COMPOSE_LAYER=saas scripts/spaceworks-compose.sh bundled up -d
```

Keep the database, Redis, MinIO and backend ports closed; only Caddy is published (80 and 443).
Set `MINIO_CORS_ALLOWED_ORIGINS` to the platform origins plus each verified custom domain, keep the
private bucket private, and do not enable credentialed CORS.

### The superadmin workflow

1. **Request.** A visitor files the form (name, contact, expected size, proposed address), or accepts
   an invitation from a space or organization. The invitation offers "Join" the inviting organization
   only when the inviter governs it; otherwise only "create my own organization". Requests unverified
   after 48 hours expire; rejected and withdrawn requests lose the applicant's personal details after 90 days.
2. **Review.** **Platform → Spaces → Onboarding** (and `/control/` → Hosting requests) shows each request.
   You can **request changes**, **reject** with a reason (the applicant is emailed), or **approve**.
3. **Approve and create.** Approval accepts the request and creates the space in one audited step,
   pre-filled from the request. The owner organization is the inviting one if the applicant chose "Join",
   otherwise a new one; you can override it. The applicant is invited as Space Manager and Email is turned
   on for the space. No trial is created unless you assign a plan with one.
4. **Subdomain.** In the space's detail drawer, **Provision subdomain** assigns `<label>.<platform domain>`.
   A space owner can instead request a custom domain; they add a TXT record and a CNAME to `origin.`,
   then verify. A domain changes only after `DOMAIN_CHANGE_COOLDOWN_SECONDS` (default 86400 in the preset).
5. **Limits and plan.** Assign a plan and, where needed, override single limits (below).
6. **Onboarding.** The Space Manager signs in and answers the setup questionnaire (areas, not modules);
   modules are switched on and off from the space's settings. Modules that a limit gates (for example
   events or email) are installed by you until the limit is lifted.
7. **Lifecycle.** Suspend, read-only, transfer ownership, scheduled archive and purge, announcements and
   per-space health are under **Platform → Spaces**. You may act in a paused or read-only space; the
   console warns first and the action is audited with `bypass_space_control`.

### Plans and limits

The effective limit for a space is, in order: the **space override**, then its **plan** (hosted spaces only), then the
**platform default** you set for that limit, otherwise **unlimited**. Nothing is set by default, so a plain install
is unrestricted. A limit only ever stops the *start* of something new; it never blocks reading, exporting, settling
an existing charge, refunds, returns, or member privacy requests, and existing data is never changed or removed.

Each space is either an **Own space** (no plan, no limits, no hosting billing) or a **Hosted space** (plan, limits,
trial and hosting billing can apply). The superadmin chooses per space; one install can mix both.

```mermaid
flowchart TD
  sw{"Hosting other makerspaces switched on?"}
  sw -- no --> all["Every space behaves as Own: unlimited"]
  sw -- yes --> type{"Hosting type of the space"}
  type -- "Own space" --> own["Plans, limits and hosting invoices do not apply"]
  type -- "Hosted space" --> hosted["Plan, trial and hosting billing apply"]
  hosted --> lim{"Limit set by a plan or an override?"}
  lim -- yes --> enf["That limit is enforced"]
  lim -- no --> unl["Unlimited (the default)"]
```

* **Plans.** Create, edit and archive plans in **Platform → Spaces → Plans**; assign one from a space's
  Manage menu. A plan may set any numeric limit, monthly allowances (email, SMS, WhatsApp, events) and
  the modules it allows. Overdue invoices restrict a space (read-only after the grace period) only while
  **Make a space read-only when an invoice is overdue past its grace period** is ticked; trials end read-only.
* **Per-space overrides.** Open a space in **Platform → Spaces → Health → Details → Limits**. Each row shows
  the effective value, where it comes from (override, plan, default, unlimited) and current usage.
  Limits cover products, assets, machines, events, bookings, staff, members, storage, monthly print
  requests, daily email and each notification channel, signed webhooks, API clients, machine-service
  requests, data exports and **guest and day passes per day**. `-1` means unlimited; a blank field
  follows the plan. The `custom_domain` switch allows a custom domain.
* **Limits by module.** Limits are grouped by module, in the same order as the module switches (Inventory, Events,
  Bookings, Membership, Notifications, Reports, Payments, Mobile, Connected devices, Shop). Every module either has
  limits or is listed as exempt with a reason in `backend/apps/makerspaces/limit_modules.py` (`bulk_import`,
  `containers`, `qr_print_batches` and `member_accounts` are counted by other limits). A guard test fails if a
  module or key is added without one or the other. New in 1.0.0: hardware requests, stock transfers, stocktake
  sessions, reimbursement claims, public-page images, scheduled reports, adapter media bytes, adapter telemetry
  samples and Anthias players (plus the card, wallet and background-eraser limits already added).
* **Platform defaults.** **Platform settings → Limits & hosting → Platform default limits** (superadmin only, audited as
  `managed_hosting.limit_defaults_changed`) sets one default per key for every space. Blank means unlimited. A space
  override (including `-1` for no limit) always wins. API: `GET/PUT /api/v1/admin/platform/limit-defaults`.
* **Warnings and notices.** From 80% of an effective limit staff see a warning on the space dashboard and in the
  area; at 100% new items are refused with a typed 409 naming the limit and telling the person to contact the
  platform operator. A sweep every 30 minutes (`sweep_limit_thresholds_task`) tells the Space Managers and every
  superadmin once per crossing of 80% and of 100%, through the in-app inbox when the space's Notifications module
  is on, and records `managed_hosting.limit_threshold_crossed`. Usage that falls back under 80% resets the marker.
  The 80% and 100% notices share a per-month key, so one space gets at most one of each per key per month even if
  usage bounces around the threshold.
* **Space Manager view.** **Usage & limits** shows every limited key of the space grouped by module with a bar, the
  80% and 100% states and where the value comes from. It is read-only (`GET /api/v1/admin/makerspace/<id>/limits`).
* **Request rate limits.** The deployment-wide API throttles (login, OTP, uploads and so on) are
  listed under **Platform → Spaces → Request rate limits**. The environment variable (`THROTTLE_<SCOPE>`)
  remains the default; you may override a scope within 10 times either side of it. **Use default** removes the override.
  Every change is audited (`managed_hosting.throttle_rate_changed`).
* **Messages.** A person who hits a limit sees which limit and, where a plan applies, its name.
* **Storage counter.** When you switch hosting on for a database that already holds objects, run
  `bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py recompute_storage` once, and again occasionally to repair drift.

### Per-space integrations and the platform fallback

Each space brings its own Stripe or Razorpay account, SMTP/email, Slack/Discord/Telegram and
other integration credentials; these are stored encrypted per space and are never visible to
another space. A space's own Slack app needs **PKCE** turned on (**OAuth & Permissions**) before it is
installed; Slack does not let it be turned off again. Its **token rotation** must be off (a rotating app is
refused at install). The platform's own SMS, push, WhatsApp, app-attestation and Stripe Connect credentials
(the platform provider settings in the console) are used only where a space has none, on every install, whatever the Hosting other makerspaces switch says
(a space's own credentials always win). The one hosting-only piece is Stripe Connect: new Connect
onboarding and new Connect charges need the switch, but a configured Connect platform keeps settling, refunding and
expiring charges already raised with the switch off. Usage of the platform credentials can be capped per space (own or hosted) by the superadmin: monthly emails, SMS,
WhatsApp, push, wallet passes and online payments through the platform rail (count and amount). There is no limit
until a value is set, and a space's own credentials are never counted. At the limit a message channel is skipped with a
recorded reason (the in-app inbox still delivers) and a new platform-rail payment page answers 409
`platform_rail_limit_reached`; offline settlement keeps working. Platform OTP caps (`otp_email`, `otp_sms`) protect your sending reputation and cost.

### Backups and tenant migration

Back up the whole install as usual (see **Backups**). To move one space, use tenant export and
**Move a space to this server**: a space travels without platform records (plans, invoices, requests,
throttle overrides), which belong to the platform. Archiving a space never strands its members' money.
Purge is permanent: export first.

### Support and abuse

Suspend a space for abuse or non-payment (reversible, reason recorded, Space Manager emailed). Use
**Platform → Accounts** and IP rules for hostile accounts, announcements for planned work, and the audit
log for evidence. Tighten a throttle scope under **Request rate limits** during an attack, then restore the default.

### Upgrade path

Upgrade like any install (see **Updating**). The migrations for this section are additive; switching
the feature on or off never needs a migration. To go from the legacy presets to this model, remove
`MANAGED_PLANS_ENABLED` from the environment so the console switch takes over, or keep it to pin the behaviour.

## Change the web address

Use this to move from a trial on `localhost` to a real name with HTTPS, or to move to another name. It is for one
server that runs its own website. It does not work for a subdomain platform, an API-only server or a Cloudflare Tunnel.

1. Where you bought the domain, add an `A` record for the name (for example `tools.example.org`). If your files are stored
   on this server, add one for `files.tools.example.org` too. Both point to the public address of this server.
2. Let TCP ports 80 and 443 in, on the server and in your provider's firewall.
3. Run the installer again and choose **9) Change the web address or turn on HTTPS**. Or run this in the install folder:

   ```bash
   bash scripts/apply-settings.sh --domain tools.example.org --tls-email you@example.org
   ```

The command stops before it changes anything if a name has no address yet. It changes every setting that holds the web
address, restarts the services and checks the site. If a step fails, it puts the old address back. The database is not
touched. `--tls-email` is needed once, for automatic HTTPS. If you use your own reverse proxy, the command keeps it and
writes a new `spaceworks-proxy.nginx.conf` for you to install.

Afterwards everybody signs in again at the new address. A passkey belongs to the old address, so people sign in with their
password and add a new passkey. At Google, GitHub or another sign-in provider, change the callback address to the new name.

Printed QR codes, member cards and certificates, station codes and links in mails that were already sent hold the old
address. Keep the old name and let your domain provider or proxy forward it, with the path, to the new one. Otherwise print
and send them again. If your files are in an outside bucket, also allow the new address in the bucket's CORS rule, or
uploads stop.

At the end the command opens the new address the way a browser does. If that fails, it warns and keeps the new settings:
check DNS and ports 80 and 443.

If the last run was cut off while the services restarted, finish it with `bash scripts/apply-settings.sh`.

## Custom domain (self-host)

On a self-hosted instance (the default — `PLATFORM_DOMAIN_SUFFIX` is **blank**) you own both DNS and
the server, so a makerspace's custom domain is **trusted the moment a superadmin sets it** — there is
no DNS TXT challenge. (The TXT-verification flow only exists to defend the shared managed `space-works.tech`
box; it stays dormant here.) End-to-end:

1. **Point DNS at the server.** Create an `A`/`AAAA` record for the hostname (for example
   `tools.example.org`) pointing at this deployment's public IP.
2. **Give the server this address.** Staff can sign in on a custom domain only over HTTPS. Follow
   [Change the web address](#change-the-web-address). Caddy then gets the certificate and forwards both the
   public site and the `/admin` staff console.
3. **Set the domain in Settings.** As a **superadmin**, open the makerspace's Settings → **Your own
   domain or frontend**, enter the hostname, and Save. It is **Verified** immediately (no TXT record,
   no Verify step): the operator's word is enough. A **Space Manager** may set a domain too,
   but theirs stays **Waiting for DNS proof** — no CORS, staff-origin, Host or TLS trust — until the
   DNS TXT record the page shows is found by **Verify domain**. The staff-auth/CORS allowlist is
   process-global (not tenant-scoped), so an unproven tenant-set origin is never trusted. See
   [own-domain-and-frontend.md](own-domain-and-frontend.md).
4. **Point the branded frontend at this backend.** Set the frontend container's
   `TENANT_ORIGIN_BOOTSTRAP=true` (resolve the makerspace by request origin) **or**
   `TENANT_TOKEN=<public_code>`, plus `TENANT_API_URL=/api`. See
   [single-tenant-frontend.md](single-tenant-frontend.md).

If an instance flips from managed → self-host after deploy, run
`bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py reconcile_selfhost_domains` once to promote any existing custom domains to trusted
(the migration does this automatically on a fresh self-host deploy). Running it is the operator
vouching for every domain it promotes, including any a Space Manager has set but not yet proven, so
check the list first: it is in the [control panel](#reaching-the-control-plane) under Makerspaces. Saving a makerspace no longer trusts its domain on its own.

## Environment reference

The variables a self-hosted deployment usually decides are below. **The complete list —
every variable the backend reads, with its default — is
[environment-reference.md](environment-reference.md).**

| Variable | Required | Purpose |
|---|---|---|
| `POSTGRES_PASSWORD` | yes | Maintenance/owner database password; never used by application processes |
| `POSTGRES_APP_PASSWORD` | yes | Separate non-owner runtime database password used by backend/worker/beat/cron |
| `SECRET_KEY` | yes | Django cryptographic secret |
| `MESSAGING_RECIPIENT_HASH_KEY` | yes (production) | Never-rotated STOP-suppression hash key; its own random value, generated once by the installer (fresh install and upgrade) and never a copy of `SECRET_KEY` |
| `MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS` | no | Every earlier `SECRET_KEY`, comma separated. They only find numbers that opted out under them, and stay for good; see [Rotate encryption and secret keys](how-to/rotate-keys.md#secret_key) |
| `ALLOWED_HOSTS` | yes | Comma-separated hostnames the backend will serve |
| `DATABASE_URL` | no | Never put this in static `.env`; the atomic ops pointer is its only Compose source |
| `CORS_ALLOWED_ORIGINS` | no | Browser origins allowed to call the API |
| `PLATFORM_STAFF_ORIGINS` | yes for the superadmin | The only origins the platform superadmin can sign in from. The installer writes your site's own origin, and the 1.0.0 updater adds it to an older self-host that lacks it; without it the superadmin cannot reach the web console |
| `API_CLIENT_ENC_KEY` | recommended | Fernet key encrypting integration secrets at rest |
| `MINIO_ROOT_USER` | yes | MinIO/S3 access key used by the backend |
| `MINIO_ROOT_PASSWORD` | yes | MinIO/S3 secret key used by the backend |
| `AWS_STORAGE_BUCKET_NAME` | no (default `evidence`) | Private object-storage bucket for evidence and print files |
| `PUBLIC_IMAGE_BUCKET` | no (default `public-images`) | Anonymous-read bucket for public item photos and makerspace logo/cover images |
| `PUBLIC_IMAGE_BASE_URL` | yes for public images | Browser public base URL for `PUBLIC_IMAGE_BUCKET` (for example `https://files.inventory.example.org/public-images`) |
| `PUBLIC_IMAGE_MAX_BYTES` | no (default `10485760`) | Maximum public image upload size |
| `PUBLIC_IMAGE_URL_TTL_SECONDS` | no (default `300`) | Presigned upload URL lifetime for public images |
| `AWS_S3_ENDPOINT_URL` | no (default `http://minio:9000`) | Backend-to-MinIO endpoint inside Compose |
| `AWS_S3_PUBLIC_ENDPOINT_URL` | yes for uploads | Browser-reachable MinIO/S3 endpoint used in presigned URLs |
| `MINIO_CORS_ALLOWED_ORIGINS` | yes for uploads | Comma-separated frontend origins allowed to POST/GET objects (sets MinIO's `MINIO_API_CORS_ALLOW_ORIGIN`; defaults to `*`) |
| `ENABLE_HTTPS` | no (default false) | Turns on SSL redirect, Secure cookies, HSTS |
| `TRUST_X_FORWARDED_PROTO` | no (default false) | Trusts `X-Forwarded-Proto` only for the TLS proxy overlay |
| `CSRF_TRUSTED_ORIGINS` | when HTTPS | `https://` origin(s) trusted for login POSTs |
| `AXES_FAILURE_LIMIT` | no (default 5) | Failed admin logins before lockout |
| `HTTP_PORT` | no (default 80) | Published frontend port |
| `EMAIL_*`, `DEFAULT_FROM_EMAIL` | no | Global fallback SMTP (per-makerspace SMTP overrides it) |
| `MANAGED_POSTGRES` | no (default `False`) | `True` on managed Postgres (Supabase): purge suspends immutability triggers via a custom GUC instead of `session_replication_role` (which needs superuser) |
| `CONN_MAX_AGE` | no (default `60`) | Persistent connection lifetime; direct/session transport is required. Transaction pooling is unsupported. |
| `CONN_HEALTH_CHECKS` | no (default `True`) | Verify a persistent connection before reuse so a restarted Postgres does not surface as a request error |
| `LOG_LEVEL`, `LOG_JSON` | no (`INFO`; JSON when `DEBUG` is off) | Log verbosity and format. Every line carries the `X-Request-ID` of the request that produced it |
| `LIVE_REDIS_URL`, `LIVE_MAX_STREAM_SECONDS` | no (Celery broker; `3600`) | Redis the live-update stream (`/api/v1/live/`) publishes and subscribes on, and the longest a single stream stays open before the browser reconnects. Empty makes the stream answer 503 and the console keeps polling |
| `METRICS_TOKEN` | no (unset) | Bearer token for `GET /api/v1/metrics/` (Prometheus text). Unset means the route answers 404 |
| `SENTRY_DSN` | no (unset) | Opt-in error tracking; the SDK is only imported when set, and PII is never sent |
| `DISABLE_SERVER_SIDE_CURSORS` | no (default `False`) | Keep the configured direct/session cursor policy; transaction pooling is unsupported. |
| `STORAGE_PRESIGN_METHOD` | no (default `post`) | `put` for Supabase Storage presigned PUT uploads (server re-validates size at attach) |
| `CRON_SECRET` | no (default empty) | Enables `POST /api/v1/internal/cron/return-reminders` (header `X-Cron-Secret`); 404s while unset |
| `DEVICE_SIGNATURE_MAX_SKEW_SECONDS`, `DEVICE_NONCE_TTL_SECONDS`, `DEVICE_ENROLLMENT_TTL_SECONDS` | no (`300`, `86400`, `900`) | Enrolled-device protocol (module `devices`): signed-request clock skew, replay-nonce lifetime (must be at least twice the skew, or startup refuses with `devices.E003`) and one-time enrollment lifetime. The backend must sit behind a server that exposes the raw request target (gunicorn `RAW_URI`, uWSGI `REQUEST_URI` or ASGI); see [device-protocol.md](device-protocol.md) |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | no (unset) | Cloudflare Turnstile on sign-in after repeated failures; dormant until both are set. The website container reads the site key too, to allow the widget in its CSP |
| `LOGIN_IP_BLOCK_ENABLED`, `PASSWORD_BREACH_CHECK_ENABLED` | no (`True`, `True`) | Automatic blocking of an IP that fails against many accounts, and the breached-password check (HIBP range API, fails open). Set the breach check `False` on an offline server |
| `WEBAUTHN_RP_NAME` | no (`Space Works`) | Name the browser shows when someone creates a passkey |
| `WEB_PUSH_VAPID_PRIVATE_KEY`, `WEB_PUSH_VAPID_SUBJECT` | no (unset) | Browser notifications; generate the key once and keep it |
| `CARD_FONT_DOWNLOADS_ENABLED` | no (`True`) | Card designs fetch Google Fonts on demand; `False` keeps the bundled faces |
| `CARD_PHOTO_MODEL_PATH` | no (`/var/lib/spaceworks/models/u2netp.onnx` in Compose) | The photo clean-up model on the `card_models` volume, shared by web and worker. Fetch it once with `scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py fetch_card_photo_model`; the clean-up button stays hidden until then |
| `MESSAGING_WEBHOOK_BASE_URL`, `MIN_NATIVE_APP_VERSION_IOS`, `MIN_NATIVE_APP_VERSION_ANDROID` | no (unset) | Public base for inbound messaging webhooks, and the oldest native app allowed to sign in |

The 1.0.0 keys above reach the backend, worker, beat and live processes through
`docker-compose.prod.yml`, each defaulting to the value above; a value in `.env` that the compose file
does not pass would never reach Django.

> **Supabase free-tier deployment** (managed Postgres + Storage, env-toggled, demo/pilot scope):
> see **[supabase-deployment.md](supabase-deployment.md)** for the full runbook. All five vars
> above default to the self-hosted behavior, so this Compose stack is unaffected unless you set them.

## Object Storage

Production Compose includes Silo (`pgsty/silo`, the maintained fork of the archived MinIO server; it keeps
the `MINIO_*` variables, ports and data layout, so existing `minio_data` volumes carry over unchanged) because the backend stores evidence photos and 3D-print files in
S3-compatible object storage by default. The backend talks to MinIO at `http://minio:9000`; browsers
use `AWS_S3_PUBLIC_ENDPOINT_URL` in presigned upload/download URLs, so that value must be reachable
from staff/requester browsers.

Public catalog images use a separate `PUBLIC_IMAGE_BUCKET` that is anonymous-readable by design.
The bundled Compose bootstrap creates it, sets `download` policy, and applies the same upload CORS
policy. Keep evidence and print files in the private `AWS_STORAGE_BUCKET_NAME`; only item photos and
makerspace logo/cover images belong in the public bucket.

For HTTPS deployments, put MinIO behind the same TLS proxy as the frontend, for example:

```env
AWS_S3_PUBLIC_ENDPOINT_URL=https://files.inventory.example.org
MINIO_CORS_ALLOWED_ORIGINS=https://inventory.example.org
```

If you expose MinIO directly on a LAN during a local pilot, set `AWS_S3_PUBLIC_ENDPOINT_URL` to the
server address and port that browsers can reach, for example `http://192.168.1.20:9000`. The MinIO
console binds to `127.0.0.1:9001` by default; keep it private or put it behind authenticated VPN/admin
access.

## Backups

The single guide to what is backed up, how often, offsite copies, restore (bundled and outside database), rolling
back an upgrade and verifying a backup is [Backup and restore](backup-and-restore.md); this section keeps the
host commands.

Operational data lives in Postgres and object files live in the `minio_data` Docker volume. Back up
both before upgrades:

```bash
scripts/spaceworks-compose.sh bundled exec -T db \
  pg_dump -U makerspace makerspace_manager > backup-$(date +%F).sql

mkdir -p backups
scripts/spaceworks-compose.sh bundled run --rm --entrypoint sh \
  -v "$PWD/backups:/backup" \
  minio \
  -c 'tar -czf /backup/minio-$(date +%F).tgz -C /data .'
```

Also keep a copy of your `.env` off the server (it holds `API_CLIENT_ENC_KEY`, without which encrypted
integration secrets are unrecoverable, and the MinIO credentials needed to read object backups).

The installer generates the encryption and fingerprint keys on a fresh install: `SECRET_KEY`,
`API_CLIENT_ENC_KEY`, `AUDIT_MAC_MASTER_KEY`, `PII_MASTER_KEY`, `PII_SEARCH_HASH_KEY` (scoped PII and finance
encryption), `ACCOUNT_PII_MASTER_KEY` (Saved details), `EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY`,
`EVENT_REGISTRATION_CREDENTIAL_KEYS`/`_KEY_VERSION`, `EVENT_STATION_PIN_PEPPER`,
`MESSAGING_RECIPIENT_HASH_KEY` and `PUSH_TOKEN_HMAC_KEY`. On a new server, a key you supply in the environment
(for example from the saved settings of a lost server) is used instead of a new one, and so are the older keys
`SECRET_KEY_FALLBACKS`, `PII_MASTER_KEY_PREVIOUS`, `ACCOUNT_PII_MASTER_KEY_PREVIOUS`,
`MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS`, `HMAC_SECRET`, `CRON_SECRET` and `TRUSTED_EDGE_INGRESS_SECRET`. Supply
`EVENT_REGISTRATION_CREDENTIAL_KEYS` and its `_KEY_VERSION` together. If the first run stops before the
settings are saved, supply the keys again on the next run. All of them are checked before anything is saved. If
the server already stores another value, setup and updates stop, change nothing and say what to do. Updates and reruns never regenerate or
replace an existing key; a key that was never declared is added once, because nothing could have used it.
Losing or changing any of them makes the data it protects unreadable, so back the `.env` up with the
database and object backups and keep it in separate custody.

To give keys to a new server, export them in the shell that starts the installer. In bash:

```bash
# Paste each value when it asks. It is not shown and does not land in the shell history.
for name in SECRET_KEY PII_MASTER_KEY PII_SEARCH_HASH_KEY; do
  read -rsp "$name: " value; export "$name=$value"; echo
done
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
unset value SECRET_KEY PII_MASTER_KEY PII_SEARCH_HASH_KEY
```

Name every key you have. Do not write `| sudo sh`: `sudo` drops exported keys. The installer asks for `sudo` itself
where it needs it, and passes the keys on. Setup prints the names of the keys it took, never a value; if one of
yours is missing from that list, the server made a new key instead. Do not use that server: start again on a clean one.

Backup and AWS KMS settings are not taken this way. Setup and updates stop when the shell has `BACKUP_AGE_RECIPIENT`,
`TENANT_MIGRATION_AGE_RECIPIENT`, a `BACKUP_ARCHIVE_..._KEY`, `PII_KEY_BROKER` or `PII_AWS_KMS_KEY_ID` (with AWS KMS
also `PII_AWS_KMS_REGION` or `PII_AWS_KMS_ENDPOINT_URL`) and the settings file does
not hold the same value. On a new server, install without them, put them into `.env` before you add the first space, and run
`bash scripts/apply-settings.sh`. Only `ACCOUNT_PII_KEY_BROKER` and `ACCOUNT_PII_AWS_KMS_KEY_ID` are saved by setup when the
file has none. See [a setting that only the app has](update-recovery.md#a-setting-that-only-the-app-has).

Restore order is database first, then object files. Stop the stack, restore the Postgres dump into the
`db` service, unpack the MinIO archive into the `minio_data` volume, then start the stack and check
`/api/v1/health/readiness/`.

### Restore one space

Each live space also gets a nightly one-space backup, and the superadmin can "Back up now" any space.
A space that is being moved to another server, or has moved, is refused and passed over by the nightly
run; a paused, read-only or archived space can still be backed up.
Those restore points are restored in the app (Backup and restore, choose the space): preview, confirm with
your password and the space's slug, then watch progress. A safety backup of the space is taken first. This
needs the server's restore key: setup makes it, and an update adds it where it is missing
(`TENANT_MIGRATION_AGE_RECIPIENT`, and the private file `/var/lib/spaceworks/ops/restore-key/identity.txt`).
Keep a copy off the server: see [Copy the keys off the server](hosting/backups.md#copy-the-keys-off-the-server).

To restore one space from a **whole-platform** backup instead, extract it on the host first. The platform
key opens whole-platform archives. Setup makes it on the server and you keep it elsewhere, so decrypt on a trusted machine and copy
only the decrypted directory to the host:

```bash
# On a trusted machine holding the platform key (do not leave the key on the server):
mkdir decrypted && age --decrypt -i platform.key spaceworks-deployment-<id>.tar.age | tar -x -C decrypted
# On the host, with the decrypted directory mounted into the backend container:
scripts/spaceworks-compose.sh bundled run --rm -v "$PWD/decrypted:/extract:ro" backend --role management   python manage.py extract_space_restore_point --username <superadmin> --source /extract --makerspace <slug>
rm -rf decrypted   # the decrypted copy holds every space's data
```

The command reads that space out of a scratch copy of the archived database (migrated to this release),
re-encrypts it to the platform key and the server's restore key, and adds it to the space's restore points
("From a whole-platform backup"), audited in the space. It refuses a link or special file in the
directory, an age identity left in it, an archive that does not cover the space, a partial legacy archive,
or one made by a newer release. Then restore it in the app as above.

### Rotate a backup key

On the `/control/` keys page, recording a rotation and purging a backup cannot be undone, so each asks you
to type a word first (`platform`, `server` or `purge`). The page shows how many backups still depend on the
earlier key, and purging the only backup left of its kind needs a second tick.

To replace the platform key (for example after a suspected compromise), generate a new age key pair on a
trusted machine, put its public key in `BACKUP_AGE_RECIPIENT` and run `bash scripts/apply-settings.sh`. To replace this server's
restore key, put the new private file beside the old one in `/var/lib/spaceworks/ops/restore-key/` (owner root,
group 10001, mode 0440), set the new `TENANT_MIGRATION_AGE_RECIPIENT`, and set `TENANT_MIGRATION_AGE_IDENTITY_FILE`
to `/run/spaceworks-restore-key/<new file name>`. Run `bash scripts/apply-settings.sh`. Keep the old file until re-encryption is done. Then record the rotation on the host:

```bash
scripts/spaceworks-compose.sh bundled run --rm backend --role management   python manage.py backup_keys rotate --kind platform --actor-id <superadmin id>   # or --kind server
scripts/spaceworks-compose.sh bundled run --rm backend --role management   python manage.py backup_keys status                                              # archives on a retired key
scripts/spaceworks-compose.sh bundled run --rm -v "$PWD/old-server.key:/old.key:ro" backend --role management   python manage.py backup_keys reencrypt --actor-id <id> [--old-identity-file /old.key]
```

Recording retires every earlier key of that kind; backups refuse a retired key from then on, so it is never
used again. One-space archives are re-encrypted to the current keys on the server (`--old-identity-file` is
only needed after a server-key rotation and is read in place for that run). Whole-platform archives are
encrypted to the platform key alone, which never lives on the server: keep them until they expire, or purge
them (`backup_keys purge --archive <id>` or the Purge button). Every step is audited.

### Restore drills

Every hour the server drills one space whose last drill is older than the configured interval (default 7 days;
0 turns drills off, in the web console under **Data & recovery > Restore drills**). A drill restores the space's latest
backup into a throwaway database with a throwaway key, checks every row and object, then destroys both; the
live database, bucket and keys are never written. A failed drill emails the superadmins. The same page turns
on the optional "archive ready" email: a link to the archive's control-plane page, never the file.

### Move a space to this server (self-host move)

[Move a space to another server](how-to/move-a-space.md) has every step, from the request to the clean-up. On this
server you run two commands: one shows the key the old server needs, the other checks the downloaded file and
imports it.

```bash
bash scripts/move-space.sh key
bash scripts/move-space.sh import ~/move.tar.age --sha256 <code shown on the old server>
```

It runs the ordinary import (admission, staging, identity decisions, materialization) and activates the
space. Every person is created: staff keep their roles, and staff and members keep their password,
authenticator and recovery codes (passkeys only when this server answers on the same domain); sessions and
devices never travel, so everyone signs in again. If an email already exists here, the import refuses
until you [link that person](how-to/move-a-space.md#someone-already-has-an-account-on-the-new-server). Re-issue kiosk station URLs and PINs afterwards. Archive
the space on the source once the move is confirmed.
`import_portable_tenant_dump --decisions-draft <new file>` writes the file for linking people, with every choice
empty, and imports nothing.

If the import stops part way, run the same command again with `--retry <import number>` (printed when it
starts). See [If the import stops](how-to/move-a-space.md#if-the-import-stops). If the source space was reopened
after the export, the file misses every later change: ask for a new export.

The source deletes self-host move exports after `SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS`
(7 days by default). Set it to 0 to disable time-based cleanup. Purging the source space
removes its move exports immediately.

## Tenant Frontends

One backend can serve **many makerspaces**. A makerspace without its own server can be hosted as an
additional tenant on another makerspace's instance — each tenant gets its own makerspace record,
public URL/slug, branding, and (optionally) its own branded domain, all isolated by makerspace
scoping. To give a tenant its own branded site, set its **Custom domain**
(`Makerspace.frontend_domain`) in the staff console Settings tab; that single field drives CORS,
bootstrap resolution, and the staff-auth allowlist. See `docs/single-tenant-frontend.md`.

Browser frontends must use publishable configuration only. Do not place HMAC secrets in JavaScript bundles.

Use `GET /api/v1/bootstrap?tenant=<public-code>` or `GET /api/v1/bootstrap?slug=<makerspace-slug>`
(or simply serve the branded site from its `frontend_domain`, which bootstrap resolves by origin) to load:

- makerspace identity
- enabled modules and workflows
- theme and branding
- publishable public API hints

The React public and staff frontends use `enabled_modules` as live navigation gates. If a tenant does
not see a workflow, check the makerspace module flags first: `self_checkout` gates public
self-checkout and staff direct handout, `printing` gates 3D-printing workflows, `stocktake` gates
stocktake, `containers` gates container tools, `qr_management` gates QR tools/scanner, and reports
appear for `reports` or printing-related workflows.

A makerspace's `frontend_domain` and its `cors_allowed_origins` (API-client origins) are used for
per-tenant browser access; only the `frontend_domain` origin may hold a staff session.



Connected printer delivery uses `DEVICE_COMMAND_LEASE_SECONDS=60` and `DEVICE_COMMAND_MAX_ATTEMPTS=10`. These positive operational knobs govern acknowledgement and bounded delivery retries. An acknowledged print may finish after its delivery lease expires. Device key rotation/revocation invalidates prior command ownership. Automatic terminal application defaults off per printer binding; staff review uses existing machine scope and charging rules.

Cloud integration: [hosting choices and operational contracts](deploy/cloud-overview.md). Full host defaults remain unchanged; managed/free is explicit and subject to release acceptance gates.
