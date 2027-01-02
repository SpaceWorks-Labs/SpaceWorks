---
title: Quick install
group: Hosting
order: 20
summary: The one-line installer - what it downloads, how to verify it, what it asks and the options it accepts.
---

# Quick install

The installer sets up a full Space Works server from a published release. It asks every question first,
shows a summary and changes nothing until you confirm.

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

Run it on a 64-bit Linux server (Ubuntu 24.04 is the supported target) as a user with `sudo`. A Mac
cannot run a SpaceWorks server: the installer refuses it. On Windows, use Ubuntu inside WSL2: see
[Windows with WSL2](#windows-with-wsl2).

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

## What you download and how to verify it

Every release publishes these assets on its GitHub Releases page:

| Asset | What it is |
| --- | --- |
| `install.sh` | The standalone installer. |
| `spaceworks-<version>.tar.gz` | The deploy bundle: exactly the host files the installer needs. |
| `release.json` | The version and commit, for the tooling inside the bundle. |
| `SHA256SUMS` | Checksums of the three files above. |
| `SHA256SUMS.sig`, `SHA256SUMS.pem` | A keyless [cosign](https://docs.sigstore.dev/cosign/signing/overview/) signature of `SHA256SUMS`, made by the repository's release workflow. |

The installer always checks the bundle against `SHA256SUMS`. It also checks the signature when `cosign` is
installed; without it, it says that only the checksum was verified. Only then does it run helpers from the
bundle, and images are pulled at that exact release tag. To check by hand:

```sh
tag=v1.0.0-main.7.abcdef012345   # a real tag from the Releases page
base=https://github.com/SpaceWorks-Labs/SpaceWorks/releases/download/$tag
curl -fsSLO $base/SHA256SUMS -O $base/SHA256SUMS.sig -O $base/SHA256SUMS.pem
cosign verify-blob SHA256SUMS --signature SHA256SUMS.sig --certificate SHA256SUMS.pem \
  --certificate-identity-regexp '^https://github.com/SpaceWorks-Labs/SpaceWorks/.github/workflows/release.yml@refs/heads/main$' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
sha256sum --check --ignore-missing SHA256SUMS      # on macOS: shasum -a 256 -c
```

To read the script before running it, download it first (`curl -fsSLo install.sh <url>`), read it, then run
`sh install.sh`. The whole script is wrapped in one function, so an interrupted download runs nothing.

## Before you start

- 64-bit (x86_64 or arm64) Linux with root or `sudo`.
- At least 2 GB RAM with 2 GB of swap space (4 GB RAM recommended) and 10 GB free disk.
- **3 GB more RAM if you run Events on a public domain.** Setup then adds a virus scanner (ClamAV) for uploaded
  files. Quick setup adds it only when the server has at least 5 GiB of free memory; otherwise it leaves the scanner
  off and says so. To choose yourself, answer **n** to quick setup and pick `bundled`, `external` or `none` at the
  file scanning question. See [Events operator setup](../events/operations.md) and
  [Turn on the virus scanner later](#turn-on-the-virus-scanner-later).
- `curl`, `tar`, `bash` 4.4 or newer and Python 3.10 or newer. The installer offers to install Python on Debian, Ubuntu
  and Fedora.
- Outbound access to `github.com`, `api.github.com` and `ghcr.io`.
- Ports 80 and 443 free (the installer warns if not).

Add `--dry-run` to rehearse: it downloads and verifies the release, checks the machine and ports, prints the
plan and exits without installing, writing or starting anything.

## What it asks

**Use quick setup? [Y/n]** is the first question, and Enter accepts it. Quick setup asks only:

1. Full website or API-only. API-only then asks for the server's domain and, if you have one, the website's address.
2. The web address. A domain name turns on automatic HTTPS (your email becomes the certificate contact); Enter
   keeps plain HTTP on this computer.
3. The makerspace name.
4. Which areas you run (inventory, machines, events, bookings, membership, and so on).
5. The timezone.
6. Your email.

Everything else takes the recommended answer: one makerspace, bundled storage, the organization named after
the makerspace, the admin username `admin` with a generated password, no control-plane web access and no
deploy runner. With Events and a domain it also adds the virus scanner when memory allows. Online payment keys are added later in
Settings.

Answer **n** for the full questionnaire. It covers, in order: hosting model (your own makerspace or several at
`/m/<slug>`, hosting other makerspaces, or the free profile), Full or API-only, HTTPS (plain HTTP on this computer,
automatic Caddy, your own reverse proxy, or a Cloudflare Tunnel), storage (bundled Silo or an outside S3 service) and
other outside services, control-plane web access, web address, organization and makerspace names, two-step sign-in for
members, sign-in providers, whether the SpaceWorks product page is shown at the site's front page (default yes), areas
and their follow-up settings, file scanning (only with Events and HTTPS), the admin account, optional Stripe keys and
the optional deploy runner. The one-line installer never asks for a repository; use `--repo` for a fork.

### Control-plane web access

The Django control plane at `/control/` is the superadmin's server-side tool. By default it is reachable only
from the server itself or through an SSH tunnel, and answers 404 everywhere else. The questionnaire asks
whether to also serve it on the site's own address (default **No**), which IP addresses may reach it, and,
with automatic HTTPS, an optional loopback tunnel port. Day-to-day platform work happens in the web
superadmin console instead. Details are in [Security hardening](security.md#control-plane-access).

### Sign-in choices

The questionnaire asks whether members may turn on two-step sign-in too (default yes). Staff always need it, so
that is not a question. It then asks which sign-in providers to offer: Google, Apple, GitHub and/or Clerk, or none
(default Google). Provider keys are entered later in the console; GitHub sign-in is for members only.

## Options

Pass options after `sh -s --`, or use the matching environment variable.

| Option | What it does |
| --- | --- |
| `--dry-run` | Checks and plan only. |
| `--version X.Y.Z` | Install that published release (1.0.0 or newer) instead of the latest (`SPACEWORKS_VERSION`). An older version than the installed one is refused. |
| `--frontend full` or `--frontend api-only` | Answer the website question up front (`SPACEWORKS_FRONTEND`). Chosen once, at first install. |
| `--repo owner/name` | Install and update from a fork (`SPACEWORKS_REPOSITORY`). |
| `--non-interactive --answers-file private.json` | Unattended install from a private (mode 0600) answers file. |
| `--resume` | Continue an install that stopped part-way. The installer prints the full command when it finds one. |
| `--yes` | Install missing system packages, such as Docker or Python, without asking. An unattended update that needs a package stops and names it without this option. |
| `--bootstrap-python` | Let the installer add Python with `apt` or `dnf` without asking. An unattended install on a server without Python 3.10+ stops without it. |
| `--profile free` | Prepare the opt-in free single-process profile. See [Cloud and providers](cloud.md#free-profile). |
| `--uninstall` [`--purge`] | Remove the services and managed files; data and backups are kept. `--purge` also deletes local volumes after a confirmation phrase. |
| `--help` | List every option and requirement. |

`SPACEWORKS_DIR` (default `/opt/spaceworks`) sets the install directory.

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh -s -- --frontend api-only
```

## Running it again

On an existing install the same command shows a menu. It never reinstalls by itself. Enter picks **4**, which
changes nothing.

| Choice | What it does |
| --- | --- |
| **1** | Update to this release. Backs up the database, updates, runs migrations and restarts. Areas and data stay as they are. |
| **2** | Change which areas are switched on. No new version. Switched-off areas keep their data. |
| **3** | Both: update, then change areas. |
| **4** | Cancel. Nothing changes (the default). |
| **5** | Set up automatic deploys with a GitHub runner. |
| **6** | Turn web access to the control panel (`/control/`) on or off. |
| **7** | Change outside services: database, Redis, storage, email. See [Hybrid setups](hybrid.md). |
| **8** | Roll back to the previous release and restore the database as it was before the update. See [Rolling back](../install-and-update.md#rolling-back). |
| **9** | Change the web address, or turn on HTTPS after a trial on localhost. See [Change the web address](../self-hosting.md#change-the-web-address). |

More about updating is in [Upgrades](upgrades.md).

## When it finishes

The installer prints one final block: the address to open, how to sign in (a generated password is saved in a
private file it names), the guided setup on the dashboard, and where `install.log` is.

**Do this on the first day: copy the keys off the server.** The last page names three files that exist
nowhere else: the platform key, the restore key and `.env`. If the server dies before you copied them, nobody can open your backups. It takes five minutes:
[Copy the keys off the server](backups.md#copy-the-keys-off-the-server).

Something does not work? See [My site is broken](../my-site-is-broken.md).

The full step-by-step guide, answers-file format and troubleshooting table are in
[Install and update](../install-and-update.md).

## Windows with WSL2

Windows can run SpaceWorks for a trial or a small site, inside Ubuntu. For a site that people depend on, use a Linux
server: when Windows sleeps, restarts for updates or shuts down, your site is offline.

1. Open **PowerShell** as administrator and install Ubuntu. Restart Windows when it asks:

   ```powershell
   wsl --install -d Ubuntu-24.04
   ```
2. Open **Ubuntu** from the Start menu. The first time, it asks for a new username and password. You need this password
   for `sudo` later.
3. In the Ubuntu window, check that system services are on:

   ```bash
   systemctl is-system-running
   ```

   **You should see** `running` or `degraded`. If you see `offline`, close Ubuntu, run `wsl --update` and then
   `wsl --shutdown` in PowerShell, and open Ubuntu again.
4. Paste the install command from the top of this page **in the Ubuntu window**, not in PowerShell. The installer offers
   to install Docker inside Ubuntu; answer yes. You do not need Docker Desktop.
5. Open `http://localhost/admin` in your Windows browser.
6. Turn off sleep in the Windows power settings. After each restart of Windows, open Ubuntu once and leave the window
   open: that starts the site again.

Other computers can reach the site only after you set up port forwarding in Windows, or a
[Cloudflare Tunnel](cloudflare-free.md). The tunnel is the easier one.

## Turn on the virus scanner later

Quick setup leaves the scanner off when the server has less than 5 GiB of free memory: 3 GiB for the scanner and 2 GiB
for the rest of SpaceWorks. After you add memory, run these steps as the install owner in the install directory.

1. Keep a copy with `cp -p .env .env.before-scanner`. In `.env`, set these four lines. Change a line that is already there; do not add a second one.

   ```text
   UPLOAD_SCAN_POLICY=clamav
   CLAMD_HOST=clamav
   CLAMD_PORT=3310
   COMPOSE_PROFILES=clamav
   ```

2. Download the scanner, then apply the settings:

   ```bash
   docker pull clamav/clamav:1.5.5-debian13-slim
   bash scripts/apply-settings.sh
   ```

The first start downloads the virus signatures and can take several minutes. If the command stops waiting before the
scanner is ready, run `bash scripts/apply-settings.sh` again. To go back, restore the copy and apply it. Files uploaded earlier are not scanned again.
