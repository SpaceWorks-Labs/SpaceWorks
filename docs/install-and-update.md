# Install and update Space Works

The step-by-step guide to installing Space Works on your own server, keeping it updated and changing
its modules. For a plain-language walkthrough read [Setting up Space Works](setup-for-makerspaces.md);
for the production reference (environment, TLS, backups, the control plane) read the
[self-hosting guide](self-hosting.md).

Optional Mixpanel analytics is off by default. Set `WEB_TELEMETRY_MIXPANEL_TOKEN` to the **public project
token** in the installation's `.env`; for EU projects also set `WEB_TELEMETRY_MIXPANEL_API_HOST=https://api-eu.mixpanel.com`.
`WEB_TELEMETRY_MIXPANEL_SDK_HOST` optionally selects a cross-origin SDK mirror with anonymous CORS
(default `https://cdn.mxpnl.com`); a mirror on the app's own origin is refused.
Then run `bash scripts/apply-settings.sh` to recreate services with the running release and rebuild the
website CSP. Other deployment methods must pass these settings to both backend and website and restart them;
static websites must set the equivalent runtime config and exact CSP origins themselves.
The shared policy lives in the [design-system product rules, rule 8.3](https://github.com/SpaceWorks-Labs/SpaceWorks-Design-System/blob/main/docs/product-rules.md)
(decision 553); this app's [environment, CSP and payload details](web-telemetry-providers.md#mixpanel-product-setup) remain here.

## Install in one line

On a 64-bit Linux server (Ubuntu 24.04 is the supported target) as a user with `sudo` (a Mac cannot
run a SpaceWorks server):

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

It installs the latest published release, asks every question first, shows a summary, and changes
nothing until you confirm. It ends with one block: the address to open, how to sign in and where the
install log is. Run the same command again later to update or change modules.

```mermaid
flowchart LR
  dl["Download install.sh"] --> bundle["Fetch the release bundle"]
  bundle --> sums{"Checksum matches SHA256SUMS?"}
  sums -- no --> stop["Stop: nothing was changed"]
  sums -- yes --> sig["Check the signature when cosign is installed"]
  sig --> ask["Answer the questions"]
  ask --> ext["Test any outside services"]
  ext --> ok{"Proceed?"}
  ok -- no --> stop
  ok -- yes --> run["Pull images at the release tag and start"]
  run --> done["Final block: address, sign-in, log"]
```

Pass options after `sh -s --`, or use environment variables:

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh -s -- --frontend api-only
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | SPACEWORKS_VERSION=1.0.0 sh
```

The older address `https://raw.githubusercontent.com/SpaceWorks-Labs/SpaceWorks/main/install.sh` still
works: it is a small script that fetches and runs the release installer above.

**Windows:** which machines the installer accepts is in [Quick install](hosting/quick-install.md). `setup.ps1` is
only a developer helper. Older native installs can still update; see the
[Windows support boundary](#windows-support-boundary).

### Inspect before running

Piping a script to a shell is convenient but asks you to trust it blindly. To read it first:

```sh
curl -fsSLo install.sh https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh
less install.sh        # read it
sh install.sh          # run it
```

The whole script is wrapped in one function, so an interrupted download runs nothing.

### Verify the download

Every release publishes `install.sh`, the deploy bundle `spaceworks-<version>.tar.gz`, `release.json`,
`SHA256SUMS` and a keyless [cosign](https://docs.sigstore.dev/cosign/signing/overview/) signature of it
(`SHA256SUMS.sig` and `SHA256SUMS.pem`), made by this repository's release workflow. The installer
always checks the bundle against `SHA256SUMS`, and also checks the signature when `cosign` is
installed (without it, it says that only the checksum was verified). To check by hand:

```sh
tag=v1.0.0-main.7.abcdef012345   # a tag from the Releases page
base=https://github.com/SpaceWorks-Labs/SpaceWorks/releases/download/$tag
curl -fsSLO $base/SHA256SUMS -O $base/SHA256SUMS.sig -O $base/SHA256SUMS.pem
cosign verify-blob SHA256SUMS --signature SHA256SUMS.sig --certificate SHA256SUMS.pem   --certificate-identity-regexp '^https://github.com/SpaceWorks-Labs/SpaceWorks/.github/workflows/release.yml@refs/heads/main$'   --certificate-oidc-issuer https://token.actions.githubusercontent.com
sha256sum --check --ignore-missing SHA256SUMS      # on macOS: shasum -a 256 -c
```

### Step by step

1. **Check the machine.** 64-bit (x86_64 or arm64) Linux with root or `sudo`; at least 2 GB RAM with 2 GB of swap space (4 GB RAM recommended; the installer warns), and 3 GB more if you run
   [Events on a public domain](events/operations.md), because setup then adds a virus scanner; 10 GB free disk;
   `curl`, `tar`, `bash` and Python 3.10+ (the installer offers to install Python on
   Debian/Ubuntu/Fedora); outbound access to `github.com`, `api.github.com` and `ghcr.io`. Docker and
   Docker Compose are installed for you once you agree. Ports 80 and 443 should be free (the installer warns).
2. **Optionally rehearse it.** Add `--dry-run`: it downloads and verifies the release, checks the
   architecture, distribution, dependencies, Docker, disk, RAM and (after the questions) the ports,
   prints the plan and exits. Nothing is installed, written or started.
3. **Run the one-liner** and answer the questions (below). Enter accepts each `[default]`. The
   questions read from your terminal even though the script arrives through a pipe.
4. **Check the summary** and answer **Proceed? [Y/n]**. Up to here nothing on the machine has changed.
5. **Wait for it to finish** (a few minutes; images are pulled and the database is initialized). The
   installer prints numbered progress and keeps a log (`install.log` in the install directory).
6. **Read the final block**: the address to open, how to sign in (a generated password is saved in a
   private file it names), the guided setup on the dashboard, and where the install log is; then the
   log, backup and uninstall commands.

The installer runs only verified code: it downloads the release bundle, checks it against the
release's `SHA256SUMS` (and the signature, when `cosign` is present) and only then runs the helpers
inside that bundle. Images are then pulled at that exact release tag.

### Options

| Option | What it does |
| --- | --- |
| `--dry-run` | Checks and plan only; nothing is installed, written or started. |
| `--version X.Y.Z` or `--version X.Y.Z-main.<run>.<sha>` | Installs that published release (1.0.0 or newer) instead of the latest (`SPACEWORKS_VERSION`). A base `X.Y.Z` picks its newest run. An older version than the installed one is refused. |
| `--frontend full` / `--frontend api-only` | Answers the frontend question up front (`SPACEWORKS_FRONTEND`); a different value than an existing install's is refused. |
| `--repo owner/name` | Installs and updates from a fork (`SPACEWORKS_REPOSITORY`). |
| `--non-interactive --answers-file private.json` | Unattended install from a private (mode 0600) answers file. |
| `--resume` | Continues an install that stopped part-way, from the step it reached. Settings you corrected in `.env` are kept. |
| `--yes` | Installs missing system packages, such as Docker or Python, without asking. An unattended update that needs a package stops and names it without this option. |
| `--bootstrap-python` | Lets the installer add Python with `apt` or `dnf` without asking. An unattended install on a server without Python 3.10+ stops without it. |
| `--profile free` | Opt-in free single-process profile ([cloud-free](deploy/cloud-free.md)). |
| `--uninstall` [`--purge`] | Removes the services and managed files; data and backups are kept. `--purge` also deletes local volumes after you type a confirmation phrase. |
| `--help` | Prints every option and the requirements. |

`SPACEWORKS_DIR` (default `/opt/spaceworks`) sets the install directory.

**Update and uninstall.** Running the one-liner again over an existing install offers to update (the
database is backed up first), change modules, or both; updates only move forward. Uninstall with
`curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh -s -- --uninstall`
(or `bash /opt/spaceworks/scripts/uninstall.sh`).

**Unattended installs** (CI, provisioning, any shell without a terminal) need an answers file; without
a terminal and without `--non-interactive --answers-file`, the installer stops before changing
anything and says so. The file holds the questionnaire's variable names; anything left out takes the
default. Minimal example (keep it mode 0600; it contains the admin password):

```json
{"schema_version": 1, "confirmed": true, "answers": {
  "ORG_NAME": "My Organization", "MSNAME": "My Makerspace",
  "ADMINEMAIL": "owner@example.org", "ADMINPASS": "a-long-private-password",
  "HTTPS_MODE": "2", "PUBLIC_DOMAIN": "space.example.org", "TLS_EMAIL": "owner@example.org"}}
```

```bash
curl -fsSL .../install.sh | sh -s -- --non-interactive --answers-file ./answers.json --frontend full
```

For a Cloudflare Tunnel with no open ports, use `"HTTPS_MODE": "4"`, `PUBLIC_DOMAIN`, `CLOUDFLARE_TUNNEL_TOKEN`
and outside storage (`"STORAGE": "2"` with the `S3_*` answers); see
[Free hosting behind Cloudflare](hosting/cloudflare-free.md).

An answer that does not apply to your choices (or a misspelt key) is rejected before anything is
installed. Rerunning `--non-interactive` on an existing install needs no answers file: it updates.

### Release selection

Upgrades only move forward. Over an existing install, `install.sh --version` with an
older release, and `scripts/update.sh --version` with an older or conflicting release, are refused
before anything is backed up or changed. Use `scripts/update.sh --rollback` to restore the previous release. See
[Rolling back](#rolling-back).

```mermaid
flowchart TD
  upd["Run the installer again or scripts/update.sh"] --> ver{"Target release older than the installed one?"}
  ver -- yes --> refuse["Refused before any backup or change"]
  ver -- no --> back["Back up the database to backups/"]
  back --> pull["Pull images and run migrations"]
  pull --> ready{"Ready?"}
  ready -- yes --> rec["Record the new version"]
  ready -- no --> imgs["Application images roll back; database stays migrated"]
  imgs -.-> want["Run --rollback if the database activity check passes"]
  rec -.-> want
```

### Troubleshooting

| Message | What to do |
| --- | --- |
| `No terminal is available to answer the installer questions` | Run it from an interactive SSH/terminal session, or use `--non-interactive --answers-file`. |
| `Windows is not supported directly` | You started a new install outside Linux. See where it can run in [Quick install](hosting/quick-install.md). |
| `macOS cannot run a SpaceWorks server` | Use a Linux server. See where it can run in [Quick install](hosting/quick-install.md). |
| `SpaceWorks requires Bash 4.4+` | Update the system, or use a newer Linux release. |
| `Could not download` / `Could not reach` | The server cannot reach `github.com`, or a proxy rewrites TLS. Check `curl -I https://github.com` and retry. |
| `Checksum mismatch` | The download was corrupted or altered. Nothing was installed; retry, and report it if it repeats. |
| `No published release ... was found` | Check `--version` and `--repo`; a fork must run its **Continuous Release** workflow once. |
| `Release X predates this installer` | `--version` named a release older than 1.0.0; pin a newer one or omit `--version`. |
| `Refusing ...: ... is installed and upgrades are forward-only` | Choose a newer release or run `scripts/update.sh --rollback`. |
| `The settings or a server file changed since they were last applied` | `.env` or a server file was changed by hand. Run the command it prints. It names the whole path of `apply-settings.sh`, so it works in every folder. It also works while the app is stopped, and starts it. |
| `The database setup was stopped, most likely because it ran out of memory` | Set a higher `SPACEWORKS_MIGRATION_MEM_LIMIT` in `.env`, as the message shows. With less than 4 GB of RAM, also add 2 GB of swap space. Then run the same command again. |
| `An update did not finish` | Run the installer again and choose **1**. It goes on where the update stopped; see [An update that was interrupted](update-recovery.md#an-update-that-was-interrupted). |
| `rollback_backup_unverified` | Check that the verified backup and matching host snapshot from the latest update are present and intact. |
| `TCP port N is already in use` | Stop the program holding it (`sudo ss -ltnp 'sport = :N'`), or choose the own-reverse-proxy HTTPS option (port 8080). |
| `At least 10 GB of free disk is needed` / `Insufficient host capacity` | Free disk on the install directory and Docker's data root (`docker info --format '{{.DockerRootDir}}'`). |
| `Warning: ... MiB RAM detected` | Add RAM or swap; the stack can be slow or restart under memory pressure. To change what each container may use, see [memory limits](environment-operations.md#memory-limits-for-containers). |
| `Docker is inaccessible` / `Docker Desktop is installed but not running` | Start Docker (`sudo systemctl start docker`, or Docker Desktop), then rerun. If you were just added to the `docker` group, sign out and back in. |
| `... holds an unfinished install. Continue it with:` | A previous install stopped part-way. Run the command it prints; it ends in `sh -s -- --resume` and names the release that was being installed. If you installed with `sudo`, it says `sudo env` before the settings; keep that. |
| `... belongs to another user, so it could not be read` | The install was started with `sudo`. Run the command it prints. Keep the folder: it may hold the keys of the install. |
| `... contains state without a completed version marker, and no install journal` | The folder holds files that no install can continue. If it has a settings file (`.env`), keep the folder: that file holds the keys of its data. Set `SPACEWORKS_DIR` to another folder for a new install. Otherwise rename the folder and run the installer again. |
| `This install already has a frontend mode` | Full/API-only is chosen at first install; see [API-only and external storage](self-hosting.md). |
| `edge_not_ready`, `edge_not_reachable` or `edge_certificate_refused` | The website is not reachable at its public address. Point the domain, and `files.<domain>` when files are stored on this server, at the server (`getent hosts your-domain.example`). Let TCP ports 80 and 443 in, on the server and in your provider's firewall. Then run the installer again with `--resume`. |
| `DNS: ... has no address yet` / `DNS: ... points to ...` | Shown before you confirm. Add the records it prints. You can go on without them, but HTTPS starts only when they work. |
| `The app did not become ready in time` | `cd /opt/spaceworks && bash scripts/spaceworks-compose.sh bundled logs backend`, fix the cause, then rerun with `--resume`. |

### Uninstalling

As the install owner, from the install directory:

```bash
bash scripts/uninstall.sh                  # stop and remove the services and unchanged managed files
bash scripts/uninstall.sh --remove-runner  # also remove the GitHub Actions runner
bash scripts/uninstall.sh --purge-local-data --confirm DELETE-LOCAL-DATA:spaceworks   # also delete local volumes
```

The default keeps your data volumes, keys, `.env`, backups and anything you edited. The purge deletes
only this install's local Compose volumes (the confirmation names the install directory); external
buckets, offsite backups and recovery keys are never touched. `--help` lists the options.

### Release rehearsal (maintainers)

Before a release push, `bash scripts/ci/install-rehearsal.sh` runs the real installer end to end in a
privileged Ubuntu 24.04 Docker-in-Docker container, from the **local working tree**: it builds that
tree's images into a local registry and serves the tree as a published release from an offline HTTPS
stand-in for GitHub, then rehearses a fresh Full install and a fresh API-only install (dry run,
health, idempotent re-run, uninstall) and an upgrade from 0.9.3 that checks the data survives and that
both `install.sh --version <old>` and `update.sh --version <old>` refuse the downgrade. Give Docker
about 10 GiB RAM and 40 GiB disk. On an 8 GiB Docker VM, cap the container and run one scenario at a
time (the build cache persists, so reruns are fast): `REHEARSAL_MEMORY=6g REHEARSAL_SCENARIOS=full bash scripts/ci/install-rehearsal.sh`,
then `api`, then `upgrade`. The script header lists its other settings.

## Full install guide

Space Works runs entirely through Docker Compose. It brings up **PostgreSQL, Redis, Silo object storage
(the maintained, S3-compatible fork of the archived MinIO), the Celery worker/beat, and database
migrations** and wires them to the app for you (the images don't bake in any addresses; the compose
file passes them in). Pick one path.

**PDF fonts.** The Noto Sans CJK fonts used for Chinese, Japanese and Korean text in PDFs (certificates, badges, labels) are fetched while the backend image is built, from a pinned upstream commit and checked against pinned SHA-256 digests (`backend/scripts/bundle_cjk_fonts.py`); nothing is downloaded at run time. Use the published or locally built backend image so PDF rendering has these fonts; a bare Python install does not have them and CJK text will not render.

### Path 1: guided pinned install (easiest; no Git clone or local build)

One script checks the host, downloads the newest published GitHub release built from `main`,
generates all secrets, pulls its published images, and creates your first admin and makerspace.

**Before you start, you need:**

- a 64-bit (x86_64 or arm64) Linux server (Debian/Ubuntu, Fedora/RHEL/Alma/Rocky, Arch or openSUSE);
  for Windows see [Quick install](hosting/quick-install.md);
- root or a user with `sudo`. The installer installs Docker, Docker Compose and tar after
  confirmation; curl, CA certificates and Python 3.10+ must exist to verify the release (Python is
  offered on Debian/Ubuntu/Fedora);
- internet access to `github.com`, `api.github.com` and `ghcr.io`, about 4 GB RAM (3 GB more with the
  Events virus scanner) and at least 10 GB free disk;
- a terminal, or an answers file for an unattended install. Prepare the answers below; required
  ports depend on your choices.

**Quick setup** is the first question, **Use quick setup? [Y/n]**, and Enter accepts it. It asks only:
Full or API-only, the web address (a domain name turns on automatic HTTPS with your email as the
certificate contact; Enter keeps plain HTTP on this computer), the makerspace name, the areas you run,
the timezone and your email. Everything else takes the recommended answer: one makerspace, bundled
storage, the organization named after the makerspace, the admin username `admin` with a generated
password, no control-plane web access, no runner, and every area follow-up at its default. With Events
and a domain it also adds the virus scanner, but only when at least 5 GiB of memory is free;
otherwise it says the scanner was left off and [how to turn it on later](hosting/quick-install.md#turn-on-the-virus-scanner-later). Online
payment keys are added later in Settings. Quick setup is interactive only; an answers file
(`--non-interactive --answers-file`) always takes the full questionnaire below.

Answer **n** for the full questionnaire, which asks these choices in order.

1. **Hosting:** your own makerspace or several, each at `/m/<slug>` (default), hosting other makerspaces, each on
   a subdomain of your domain (platform domain required), or the [free profile](hosting/cloud.md#free-profile).
2. **Frontend:** **Full** (default) runs the web app and the API; **API-only** runs only the backend, for
   mobile apps and integrations, with no website container. API-only then asks for the website's HTTPS
   origin(s) if you host it elsewhere (such as Netlify); leave it blank when there is no website, and
   emailed links use this server until you set `PUBLIC_APP_BASE_URL` in `.env`. Pass
   `--frontend full|api-only` (or `SPACEWORKS_FRONTEND`) to `install.sh`/`setup.sh` to answer it up
   front; a noninteractive answers file uses `"RUN_FRONTEND": "1"` (Full) or `"2"` (API-only). The
   choice is made once, at first install, and recorded as `SPACEWORKS_RUN_FRONTEND=yes|no`; updates and
   rollbacks keep it, and a contradicting `--frontend` on an existing install is refused.
3. **HTTPS:** plain HTTP for a trial on this computer only (default), automatic Caddy (domain/certificate
   email), your own reverse proxy, or a [Cloudflare Tunnel](hosting/cloudflare-free.md) with no open ports
   (needs outside storage). Platforms use automatic HTTPS; API-only requires HTTPS. Own-proxy setup writes
   `spaceworks-proxy.nginx.conf` and prints DNS, Certbot, installation and reload steps.
4. **Storage:** bundled Silo (default), or external S3 endpoint/region, separate private/public
   buckets, access/secret keys, public-image base URL and PUT/POST presigning.
5. **Control-plane proxy:** website access to `/control/` (default off), allowed peer IPs/CIDRs and,
   with automatic HTTPS, an optional loopback HTTPS SSH-tunnel port. The hosting-other-spaces layer (`saas`) and API-only behind your
   own proxy skip this choice. See [control-plane access](PROJECT-STATUS.md#admin-control-plane-superadmin-only).
   The recommended answer is the default, **No**: the control plane is then reachable only from the
   server itself through the SSH tunnel, so give a tunnel port (automatic HTTPS only) if you want it; with
   neither, `/control/` is off and the web superadmin console covers platform work. Choosing **Yes** serves `/control/` on the site's own address;
   if you do, give an IP allowlist and keep MFA on. The managed-hosting limiter is never asked about
   and stays off. Every hosting shape is compared in [choose your hosting](choose-your-hosting.md).
6. **Web address:** hostname/IP if not already supplied.
7. **Organization name:** created as the owner of your makerspace.
8. **Makerspace name:** then the first tenant subdomain on a platform.
9. **Two-step sign-in for members:** let members turn it on too (default yes). Every staff role always needs
   it, so there is no staff question; the platform superadmin may enroll.
10. **Sign-in providers:** Google, Apple, GitHub and/or Clerk, or none (default Google). Keys come later in
    the console; GitHub is member-only. Then **Show the SpaceWorks product page at your site's front
    page? [Y/n]** (default yes, quick setup keeps yes). Answer **n** for a space that wants its own
    home at `/`: the front page then opens your space (or the `/spaces` directory when there are
    several). Change it later with `bash scripts/apply-settings.sh --landing on|off` (`HUB_LANDING_ENABLED`); see [The SpaceWorks front page](how-to/front-page-and-features.md).
11. **Areas and follow-ups:** enable every area [y/N], or choose each in order: Inventory
    [Y/n], Machines [Y/n], Events [y/N], Bookings [y/N], Membership [y/N], Online payments [y/N],
    Reports [Y/n], Chat alerts [y/N]. Each yes asks its settings immediately: loan limits/renewals,
    self-checkout/kiosk, charges/currency/request access, reminder leads, event
    audience/currency, admission/vouches/application form and optional plans/renewals as applicable.
    Then organization labels [y/N], timezone [UTC], quiet hours [22:00–08:00] and daily digests [y/N].
    With Events and HTTPS it asks about **file scanning**: `bundled` (default, 3 GB more RAM), `external` or
    `none`. The edition is derived from the selected areas.
    See [all follow-up questions/defaults](setup-for-makerspaces.md#area-follow-up-questions).
12. **Admin:** username, email and password (blank generates one).
13. **Stripe:** optional secret/webhook key pair only with Online payments; uses the area currency.
14. **Repository:** `SpaceWorks-Labs/SpaceWorks` or your fork. Asked only from a source checkout.
15. **Runner:** automatic GitHub Actions deploys [y/N], offered on Linux with running systemd.

Enter accepts each displayed default; invalid answers are asked again. One summary shows every choice,
the services and host actions before **Proceed? [Y/n]**. Answering no leaves the install directory absent
and runs no package manager or Docker changes. Only the pinned release is downloaded into temporary
storage before confirmation. The summary explains: "migrate builds the database tables. It runs once
and stops. It's required." and "orchestration is a start-up safety check. It runs once and stops.
It's required." It shows whether the runner will be installed. Production creates your admin and
makerspace, with no demo/example data.

### One command for everyone, forks included

The one-line installer installs and updates from the main project, and does not ask. To use your fork, name it
with `--repo`:

```bash
curl -fsSL https://github.com/YourName/SpaceWorks/releases/latest/download/install.sh | sh -s -- --repo YourName/SpaceWorks
```

`SPACEWORKS_REPOSITORY=YourName/SpaceWorks` on the `bash` side of the pipe does the same. The choice is
saved in the install's `.env`, so every later update, installer re-run and the deploy runner keep
following that repository, and its images (`ghcr.io/yourname/spaceworks-*`). Before a fork can be
installed it must have published a release: run its **Continuous Release** workflow on `main` once (fork
→ Actions → enable workflows → Continuous Release → Run workflow). The installer refuses a repository
with no published release and says so. GitHub may create a fork's images as **private** packages, which
a server cannot pull: on your profile or organization → **Packages**, open `spaceworks-backend` and
`spaceworks-frontend` → **Package settings → Change visibility → Public** (once, after the first release).

### Who runs it, and where it goes

Run it as your normal user. It asks for your `sudo` password when it needs root, adds you to the
`docker` group if required, and leaves the install owned by you. `curl … | sudo bash` also works and
keeps the install (and its optional runner service) owned by root. `bash install.sh --help` prints the
options and checklist, and `--dry-run` runs every check, without changing anything.

It installs to `/opt/spaceworks`; set `SPACEWORKS_DIR` on the `bash` side of the pipe to override that.
It detects x86_64/aarch64 and the host
distribution, checks dependencies, Docker, ports, disk space and existing state, then installs missing
Linux dependencies through apt, dnf/yum, pacman or zypper. It verifies release availability before
deploying; the downloaded source and backend/frontend images are pinned to the tagged release.

It prints your URL and login when it finishes and offers automatic deployment from published GitHub
releases. Installs and updates pin `X.Y.Z-main.<run>.<12-hex sha>` images. `setup.sh` pulls published
images by default; developers can explicitly build locally with `bash setup.sh --build`.

### Running the installer again

Run the same curl command later and an existing install shows a menu. It never silently reinstalls or
reruns first-instance setup. Every choice is listed in
[Quick install, Running it again](hosting/quick-install.md#running-it-again): updating, changing areas, automatic
deploys, control panel access, outside services and rolling back. Enter cancels.

An update rerun uses the latest main archive's updater. After the database backup it installs the
closed host runtime bundle, retaining previous files in `backups/host-config-*` and refreshing the
Compose trust records before deployment.

### Hybrid setup: outside database, Redis, storage and email

Every component runs on your server by default, and quick setup always keeps all of them there. In the full
questionnaire you can move any one of them to an outside service and leave the rest local. Nothing about the
other components changes, and each outside service is tested before setup starts anything.

| Component | Enter (default) | Outside option | Answers-file keys |
| --- | --- | --- | --- |
| Website | Full: web app and API on this server | API-only, with the website hosted elsewhere (or none) | `RUN_FRONTEND`, `SITE_ORIGINS` |
| Database | Bundled PostgreSQL 16 | Any PostgreSQL 16 or 17: Supabase, Neon, Amazon RDS, your own | `DATABASE_CHOICE` (`1`/`2`), `EXTERNAL_DB_URL`, `EXTERNAL_DB_DIRECT_URL` |
| Redis | Bundled Redis | Any `rediss://` Redis (Upstash, Redis Cloud, ElastiCache), or **none** (cron mode) | `REDIS_CHOICE` (`1` bundled, `2` outside, `3` none), `EXTERNAL_REDIS_URL` |
| File storage | Bundled Silo | Any S3-compatible service: Cloudflare R2, Backblaze B2, Amazon S3, Supabase Storage | `STORAGE` (`1`/`2`), `S3_ENDPOINT`, `S3_PUBLIC_ENDPOINT`, `S3_REGION`, `PRIVATE_BUCKET`, `IMAGE_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `IMAGE_BASE_URL`, `STORAGE_PROFILE` (`limited`/`full`), `PRESIGN_METHOD` |
| Email | Set up later in the staff console, **Platform settings > Email** | An SMTP server now (API providers such as Resend, Postmark, Brevo, SES, Mailgun and SendGrid are chosen in the staff console) | `EMAIL_CHOICE` (`1`/`2`), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_TLS`, `SMTP_FROM`, `SMTP_TEST` |
| Sign-in | SpaceWorks accounts only (password, phone, passkeys, the providers picked in the console) | Also **Supabase Auth** (project URL) or **Firebase Auth** (project ID, web API key, auth domain), so members sign in with the accounts they already have there | `SIGNIN_CHOICE` (`1` accounts only, `2` Supabase, `3` Firebase), `SUPABASE_URL`, `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_API_KEY`, `FIREBASE_AUTH_DOMAIN` |

File storage is asked first. A single follow-up question then covers the database, Redis, email and sign-in ("Use an
outside database, Redis, email server or sign-in service instead of any of those?"); answer `n` and everything else stays
on this server. A noninteractive answers file opens that question simply by naming `DATABASE_CHOICE`, `REDIS_CHOICE`,
`EMAIL_CHOICE` or `SIGNIN_CHOICE`.

**Sign-in: Supabase Auth or Firebase Auth.** These are extra member sign-in providers, like Google: SpaceWorks keeps
its own accounts, roles, two-step sign-in and audit, and the outside service only proves who the person is. Staff and
the platform keep their password and two-step sign-in. Every value asked is a public identifier (never a secret).
Setup adds the provider **switched off**; turn it on in the staff console under **Platform settings > Single sign-on**.
For Supabase, add `https://<your site>/auth/supabase/callback` to *Auth > URL Configuration > Redirect URLs*, and the
project must sign tokens with asymmetric keys (RS256/ES256; a legacy HS256 project is refused until it rotates). For
Firebase, add your site's domain to *Authentication > Settings > Authorized domains*; the website loads the Firebase SDK
only when a Firebase provider is on, and `IDENTITY_PROVIDER=firebase` lets its CSP do so. An unverified email never
links to an existing account automatically: the member signs in the usual way and links the provider from their
account settings. Auth0, Clerk, Cognito, Keycloak, Authentik, Azure AD and Okta need no special kind: add them as a
generic OpenID Connect provider.
Choosing **3, None (cron mode)** runs with no Redis at all; see below. The cloud files
(`docker-compose.managed-brokerless.yml`, [mix and match](deploy/mix-and-match.md#redis-optional)) are the equivalent for provider hosting.

**Redis: none (cron mode).** Choose `3` to install without Redis. Setup then leaves out Redis, the worker and the beat
process (`docker/compose.no-redis.yml`):

- background jobs (emails, notifications, exports) run inside the request that starts them, so a slow provider can make
  that one request slower;
- scheduled jobs (return reminders, expiries, retention sweeps, renewals) run from a scheduler container that calls
  `python manage.py run_scheduled_tasks --due-only` once a minute, so a job fires at most about a minute late;
- the cache is kept in the database, and live screens poll instead of streaming.

This suits a small space with a few people online at once. It is not the free profile: the HTTP tick that profile uses
is not switched on, and a server with many simultaneous users is better served by choosing `1`. The check at the end of
setup expects no worker and confirms that the scheduler loop is running. You can move between none, bundled and outside
Redis later with `bash scripts/switch-services.sh redis`; jobs still queued in an old Redis are dropped by the switch.

**Database.** Give the owner login (on Supabase, the `postgres` user) as a direct or session-mode URL with
`?sslmode=require`. Setup creates its own limited login on that server (`spaceworks_app`) with a generated password;
the owner login is used only by the one-shot set-up and migration jobs and is never given to the running services. The
database must be empty on a first install: setup refuses one that already contains tables, so nothing is overwritten.
A **transaction pooler** (Supabase port 6543, a Neon host containing `-pooler`) is refused with an explanation, because
the application holds advisory locks and `pg_dump` and migrations cannot run through one. A **session pooler**
(Supabase port 5432 on the `pooler.supabase.com` host) works for the running services; setup then also asks for the
direct URL, which migrations and backups use, and records `DATABASE_CONNECTION_MODE=session`.

**Storage profile.** `limited` suits R2, B2, Supabase Storage and most services: uploads use a presigned PUT, the
upload size is checked after the upload, and there is no object history. `full` is for Amazon S3 or MinIO with
versioning turned on (presigned POST with a size policy, version history). Setup records your answer in
`storage-config/capabilities.json` (no credentials) and the application never treats a limited store as the stronger
kind. Create a CORS rule on the private bucket for your website origin yourself.

**What setup tests, and what each test proves.** Before it writes the database pointer or starts a container, setup
runs these checks inside the backend image and prints one plain-language line per check, with the fix when one fails:

| Check | Proves |
| --- | --- |
| Database | The server is reachable, TLS is in use off your network, it is PostgreSQL 16 or 17, the image has the matching `pg_dump`, the login can create roles (for the limited login) and a table in the `public` schema, the `pgcrypto` and `pg_trgm` extensions are available, and (first install) the database is empty |
| Redis | `PING` answers and a value can be stored and read back |
| Storage | Both buckets open; write, read and delete work on the private bucket; a signed browser upload and download work through the browser-facing address; the public bucket is served at the public image URL; for `full`, versioning is on |
| Email | The SMTP host accepts the login, and (if you asked) a test message to the admin address is accepted |

If a check fails, nothing was started. Fix the named value in `.env` (or at the provider) and run `setup.sh` again.

**Backups and updates.** The pre-update backup and the in-app backup use the PostgreSQL client that matches the
server's major version (16 and 17 ship in the image) and refuse a transaction pooler with a message naming
`DATABASE_URL` and `SPACEWORKS_MAINTENANCE_DATABASE_URL`. The disaster restore also works against an outside
database: it runs the same steps (pre-restore dump, replace, rollback if anything fails) from a one-off backend
container, using the version-matched `pg_dump`/`pg_restore` (16 or 17) and the **owner** login
(`SPACEWORKS_MAINTENANCE_DATABASE_URL`, the direct or session connection, never the transaction pooler and never the
narrow runtime login). See [Restore into an outside database](#restore-into-an-outside-database).

#### Restore into an outside database

For a disaster restore on a new server whose `.env` has `SPACEWORKS_DATABASE=external`, use the root-owned
launcher with the full, resolved path to the install directory. For a restore requested in the console, use its
restore ID:

```bash
sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore "<install-dir>" <restore-uuid>
```

For a downloaded archive, this command imports it and starts the restore:

```bash
sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py import-backup "<install-dir>" <archive.tar.age> <superadmin-username> [expected-sha256]
```

- **Confirmation.** The outside database always holds the freshly migrated tables, so the restore refuses to
  replace it unless it holds no accounts yet or you confirm. Add `--replace` after the restore ID on the
  `restore` command, pass `SPACEWORKS_RESTORE_REPLACE=1` to the launcher through `sudo`, or type the database
  name when asked.
- **Safety.** The runtime pointer and the owner login must name the same database; a pre-restore dump is written to
  a root-only directory before anything is replaced and is put back if the restore fails or is interrupted. The
  archive's own dump is used only when its bytes match the archive's signature.
- **Version.** The client is chosen by the server's major version (16 or 17); a different server major is refused.
- **Pooler.** Use the direct connection or the session pooler (Supabase port 5432); a transaction pooler is refused.
- **Provider limits.** If the provider will not let the owner end its own internal sessions, that step is skipped with
  a notice; the restore itself still runs. After the restore the narrow runtime login is re-granted automatically.

The bundled-database path is unchanged.

**Changing a component later.** `bash scripts/switch-services.sh status` shows where each component runs.

| Command | What it does |
| --- | --- |
| `Change outside services` (installer menu) | When you rerun the installer on an existing install, option 7 opens `scripts/switch-services.sh` for the database, Redis, storage and email |
| `bash scripts/switch-services.sh redis` | Switches Redis between this server and an outside URL, after you confirm that waiting jobs are dropped. Tests the new Redis first and restores the previous `.env` if anything fails |
| `bash scripts/switch-services.sh email` | Switches between control-panel email and an SMTP server |
| `bash scripts/switch-services.sh storage --files-copied` | Points at another S3-compatible service. Objects are never copied for you: copy both buckets first (`mc mirror`), then run it. Moving files back onto this server is a reinstall-time choice |
| `bash scripts/switch-services.sh undo` | Puts the previous settings back after a switch that a power cut broke off. A switch that you stop, or that fails, does this by itself |
| `bash scripts/switch-services.sh database` | Refuses, and prints the steps. The database holds every record, so it is never switched in place or silently |

To move the database in either direction, take a backup (Settings, Backups). Run `setup.sh` in a new folder
and choose an empty outside or local database. Import and restore the archive with the launcher command above,
using the new install path. Check the restore before retiring the old install. The old database is untouched throughout.

#### Worked example: your server, Cloudflare R2, Supabase, Upstash and Resend

Backend and website on your own server, files in Cloudflare R2, the database on Supabase, Redis on Upstash, and email
through Resend. Prepare these first (provider prices and screens change; check them in your own account):

1. **Supabase:** a new project (PostgreSQL 15 is not supported: choose 16 or 17). From the connection settings copy the
   **direct** connection string (host `db.<ref>.supabase.co`, port 5432) with the `postgres` password. If your server has no
   IPv6, copy the **session pooler** string (port 5432, host `...pooler.supabase.com`) as well. Never the transaction
   pooler (port 6543). Leave the project's `public` schema empty.
2. **Cloudflare R2:** two buckets, for example `sw-private` and `sw-public`; an API token with object read and write on
   both; the public bucket on a custom domain such as `img.example.org`; a CORS rule on `sw-private` allowing your site
   origin with `PUT`, `GET`, `HEAD` and `ExposeHeaders: ETag`.
3. **Upstash:** a Redis database; copy the `rediss://default:<password>@<host>:6379` address.
4. **Resend:** verify your sending domain. Resend is chosen in the staff console after install (**Platform settings > Email**). To configure it during setup instead, answer SMTP with host `smtp.resend.com`, port `587`, user
   `resend`, the API key as password, STARTTLS yes.

Then run the installer (`curl ... | sh`, or `bash setup.sh`), answer **n** to quick setup, and give:

| Question | Answer |
| --- | --- |
| Hosting model, website | `1`, `1` (Full) |
| HTTPS, domain | `2` (automatic HTTPS), `tools.example.org` |
| File storage | `2` |
| S3 endpoint | `https://<account-id>.r2.cloudflarestorage.com` |
| Address browsers use | Enter (same endpoint) |
| Region | `auto` |
| Private / public bucket | `sw-private` / `sw-public` |
| Access key / secret | The R2 token's key pair |
| Public image base URL | `https://img.example.org` |
| Storage profile | `limited` |
| Use an outside database, Redis or email? | `y` |
| Database | `2`; the Supabase URL (session pooler if IPv4-only); if it is a pooler, the direct URL too |
| Redis | `2`; the Upstash `rediss://` address |
| Email | `1` (set up later in the staff console) or `2` with the SMTP values above |

The equivalent noninteractive answers (`--non-interactive --answers-file private.json`, `schema_version` 1, `confirmed`
true) use these keys under `answers`: `DATABASE_CHOICE` `"2"`, `EXTERNAL_DB_URL`, `EXTERNAL_DB_DIRECT_URL`,
`REDIS_CHOICE` `"2"`, `EXTERNAL_REDIS_URL`, `STORAGE` `"2"`, `S3_ENDPOINT`, `S3_REGION` `"auto"`, `PRIVATE_BUCKET`,
`IMAGE_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `IMAGE_BASE_URL`, `STORAGE_PROFILE` `"limited"`, `EMAIL_CHOICE`
`"1"`, plus the usual `ORG_NAME` and `ADMINEMAIL`.

Setup then tests Supabase (reachable, PostgreSQL 16 or 17, TLS, matching `pg_dump`, can create the limited login and a
table, empty database), Upstash (`PING`, a stored value), and R2 (both buckets, a signed upload and download through
the browser-facing address, the public image URL). Only when all pass does it write the database pointer and start the
services. R2 is a limited store, so an upload's size is checked when it is finalised and there is no version history; take
off-server backups of the R2 buckets and of the database through Supabase as well as the in-app backup. None of this has
been run against live Supabase, R2, Upstash or Resend accounts for 1.0.0; the files, scripts and settings were checked
statically.

For other compute (Render, Railway, Cloud Run, Kubernetes) and for every provider's endpoint rules, see
[mix and match](deploy/mix-and-match.md).

### Path 2: manual prebuilt-image setup

Pull the two published images and start the stack, after `cp .env.example .env` (fill in the few
values it asks for):

```bash
export MAKERSPACE_IMAGE_TAG=latest        # or pin a release, e.g. 0.5.1-main.42.a1b2c3d4e5f6
bash scripts/init-host-orchestration.sh   # one-time root-owned pointer/key/config state
scripts/spaceworks-compose.sh bundled up -d
```

With the default repository this pulls **`ghcr.io/spaceworks-labs/spaceworks-backend`** and
**`ghcr.io/spaceworks-labs/spaceworks-frontend`** and brings up the full stack automatically.

## Updating

Every merge to `main` builds a release: `.github/workflows/release.yml` publishes the Docker images and
the GitHub release. A server picks it up in one of two ways.

### Automatic deploys with GitHub Actions (recommended)

A GitHub Actions runner on your server receives a `deploy` job right after each release is published
and runs the updater locally. Nothing is pushed into your server and no port is opened for GitHub. You
need a **Linux server with systemd** and **admin access to the GitHub repository** you install from.

1. **Install the runner on the server.** Answer **yes** to *"Install a GitHub Actions runner on this
   server for automatic deploys?"* during setup, or later run, as the install owner:

   ```bash
   bash scripts/install-runner.sh
   ```

   It asks for a **registration token**. Get it on GitHub: the repository → **Settings → Actions →
   Runners → New self-hosted runner**, then copy the token shown in the `config.sh` command (it expires
   after an hour). Paste it at the prompt; it isn't echoed or saved. The script downloads GitHub's
   runner, checks it against GitHub's published checksum, registers it with the label
   `spaceworks-prod`, and runs it as a system service owned by the SpaceWorks install owner.
2. **Check the runner is online.** Settings → Actions → Runners shows it as **Idle** with the label
   `spaceworks-prod`.
3. **Turn deploys on.** Settings → **Secrets and variables → Actions → Variables → New repository
   variable**: name `SPACEWORKS_DEPLOY`, value `true`. Without it the deploy job is skipped, so a repo
   or fork with no runner never waits forever.
4. **Lock down who can reach the runner** (required; see [Runner security](#runner-security) below):
   - Settings → **Actions → General → Fork pull request workflows** → *Require approval for all
     external contributors*.
   - Protect `main` so only you can merge (Settings → Branches → `main` → restrict who can push, and
     apply the rule to administrators).
   - In an organization, put the runner in a runner group limited to this repository (and, if your plan
     offers it, to `release.yml` on `refs/heads/main`).
5. **Test it.** Merge something to `main`, or re-run the latest *Continuous Release* workflow. The run
   ends with a `deploy` job that runs on your server:

   ```bash
   bash "$SPACEWORKS_DIR/scripts/update.sh" --force --no-module-changes --version <that release>
   ```

   It takes a database backup, pulls the release, runs the orchestration check and `migrate`, waits
   for the app to report healthy. If it doesn't, the old release starts again when no migration ran; otherwise the
   site stays closed and the log prints the command that continues the update. Overlapping
   deploys queue rather than run together. The job log on GitHub shows each step, and the database
   backup taken before the update stays in `backups/` on the server.

To remove the runner: `bash scripts/install-runner.sh --remove` (it asks for a removal token from the
same Runners page), then delete the `SPACEWORKS_DEPLOY` variable.

### Manual updates

Run an update by hand as the install owner:

```bash
bash scripts/update.sh --force
# Or deploy an exact published main release:
bash scripts/update.sh --force --version 0.9.1-main.42.a1b2c3d4e5f6
```

The updater locks, backs up PostgreSQL to `backups/`, pulls pinned images, starts the stack through its
migration and orchestration gates, waits for readiness, records `.spaceworks-version`, and removes
successful run-once containers. A failed deployment attempts to restore the previous application images.
Forward database migrations remain applied; the backup is never restored automatically and does not
include uploaded files. See [recovery instructions](update-recovery.md).

During a forward migration from an earlier 1.0 source build, the updater checks for known account-profile
and machine-access drift and prints a summary of any committed repairs. See the
[1.0.0 upgrade guide](upgrade-to-1.0.0.md#repair-for-earlier-10-source-builds).

### Rolling back

Rerun the installer and select **8) Roll back to the previous release and restore the pre-update database**, or run this from the install directory as its owner:

```bash
bash scripts/update.sh --rollback
```

Pause automatic deploys and any outside database writers first. The updater checks the verified
pre-update dump and host snapshot. It exits with `rollback_post_update_activity` if it finds
post-update activity, including audit entries, money changes and access changes. The message names
the database tables that were written (names only, never content) and, if messages went out, how many. A message
that was already waiting before the update and is sent afterwards counts too. Roll forward with
a fixed release instead. If activity
first appears after the updater stops local writers, it restarts the current release and records the
abort in `deployment.log`.

A different message, `rollback_unclassified_tables`, means the database has tables this release does
not know, so it cannot watch them. Nobody wrote anything. Roll forward with a fixed release and report
the table names.

When the checks pass, the updater keeps a separate dump in `backups/before-rollback-*.dump`, restores
PostgreSQL and the host snapshot, and starts the previous release on its pinned images. It records
the result in `deployment.log` and updates `.spaceworks-version` after the previous release starts.
Use a matching object-storage backup to recover uploaded files.

Rollback uses the shared host operation lock. On Windows, run it inside WSL2. An outside PostgreSQL
server requires a dedicated SpaceWorks database and its direct or session owner connection. Backups
made by older updaters without the required database watermarks need the supervised
[database recovery procedure](update-recovery.md#restore-a-pre-update-sql-dump).

The automatic failed-update fallback can restart the prior application images while retaining forward
migrations. The explicit rollback command restores the database only when the activity checks pass.
`--version` continues to refuse older targets.

Explicit `MAKERSPACE_BACKEND_IMAGE` / `MAKERSPACE_FRONTEND_IMAGE` values override the repository-derived
image names. Forks need their own published release, runner and `SPACEWORKS_DEPLOY=true` variable.
The installer prints the GitHub steps and preserves runner registration on reruns; use
`bash scripts/install-runner.sh` later to install or replace it, or `--remove` to remove it.
See [operator update steps](self-hosting.md#updating).

### Runner security

This repository is public. GitHub recommends self-hosted runners only for private repositories: a fork's
pull request can change workflows to target your runner. The runner controls Docker, effectively root
on this server. Require approval for **all external contributors'** workflow runs; restrict the runner
to this repository (and `release.yml` on `refs/heads/main` through a runner group where available).
Never add the self-hosted label to a `pull_request` workflow. The deploy job uses no checkout or
third-party actions. Keep runner auto-updates enabled. Read the
[required runner security settings](self-hosting.md#security) before enabling automatic deploys.

## Upgrades and module changes

Updates select the newest main release from GitHub. An interactive update reviews the live area switches
after the new release is healthy. The useful explicit forms are:

```bash
bash scripts/update.sh --force --modules                    # update, then review modules
bash scripts/update.sh --force --no-module-changes          # update images only
bash scripts/update.sh --modules-only --makerspace my-space # modules only; no release check
bash scripts/update.sh --all-modules --without=bookings,payments \
  --makerspace my-space --confirm-removals
bash scripts/update.sh --all-modules --all-makerspaces      # explicit cross-tenant target
```

Modules belong to a makerspace through `Makerspace.enabled_modules`, not to the deployment as a whole.
When more than one makerspace exists, select one with `--makerspace <slug>` or deliberately target all
with `--all-makerspaces`; non-interactive updates refuse to guess. `--modules` requests the interactive
area menu, while `--modules-only`, `--areas=inventory,machines,...`, `--all-modules`, `--without=a,b`,
`--confirm-removals` and `--no-module-changes` support explicit operator and automation flows.

**Upgrading to 1.0.0 (first prepared for the unpublished 0.11.0 candidate): the control plane.** `/control/` is now server-only by default, enforced by Django as
well as the proxies: with `CONTROL_PLANE_PROXY=false` the website answers 404 for it, and it opens only on
the server and through the SSH tunnel (`CONTROL_PLANE_TUNNEL_PORT`). Nothing is migrated: an install that
set `CONTROL_PLANE_PROXY=true` keeps its website route and allowlist exactly as before. We recommend the
tunnel, or at least an allowlist plus MFA; see [Reaching the control plane](self-hosting.md#reaching-the-control-plane).
Everyday platform work (IP rules, account disable and two-step reset, request queues, restore drills,
self-host moves) is in the web superadmin console under Platform settings.

Turning an area off hides its surfaces and calls `uninstall_module`; it does **not** delete rows.
`purge_module_data` is a separate destructive command and is never called by setup or update. See
[Choosing modules](choosing-modules.md) for the areas, the per-module commands and purging.

## Object storage: MinIO is archived, Space Works now uses Silo

The MinIO server project has been archived and no longer receives releases or security fixes, so from
**0.9.0** Space Works stores evidence photos, images and documents in
[**Silo**](https://github.com/pgsty/silo) (`pgsty/silo`) instead — the maintained community fork of
MinIO. It speaks the same S3 API and keeps MinIO's `MINIO_*` settings, ports (9000 API, 9001 console)
and on-disk format, so nothing changes in your `.env`.

- **Existing installs switch automatically** on their next update. Silo reads the existing
  `minio_data` volume as-is: buckets, object versions, versioning and public-read settings carry over
  with no migration step. The Compose service and volume keep the name `minio` on purpose, so endpoint
  URLs such as `http://minio:9000` stay valid.
- **Back up `minio_data` before that first update** (see the [self-hosting guide](self-hosting.md#backups)).
  Silo does not guarantee a rollback to MinIO once it has written to the volume.
- The image is pinned with `SILO_IMAGE_TAG`; the old `MINIO_IMAGE_TAG` and `MC_IMAGE_TAG` settings are
  no longer used and can be removed from `.env`.
- Silo is licensed AGPL-3.0, the same as MinIO.

## Windows support boundary

Where a **new** install can run is in [Quick install](hosting/quick-install.md). This section is only for older
installs that already run natively on Windows. `setup.ps1` is only a developer helper.

- **Tier 1 — native (existing installs):** run and upgrade an existing native install with Docker
  Desktop plus Git Bash (`scripts/update.sh`, or the installer's re-run menu). Because native Git Bash
  normally has no `flock`, the updater falls back to a PID/timestamp directory lock, automatically
  clears a dead owner's lock, and provides `--override-lock` for a verified wedged or unreadable owner.
- **Tier 2 — WSL2 required:** in-place restore, backup import and compound host orchestration. Those
  supervisors depend on Linux AF_UNIX sockets and root-owned-file trust semantics with no native Windows
  equivalent; this tier does not have native parity.
