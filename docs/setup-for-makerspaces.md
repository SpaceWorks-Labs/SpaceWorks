# Setting up Space Works — Open Source Makerspace Manager (plain-language guide)

This guide is for makerspace organisers who are **not** software developers. It walks you through
running Space Works on a computer at your space, step by step. You don't need to understand
the code — just follow along.

You'll need about **30 minutes** and one **always-on computer** (any spare PC, a Mini-PC, or an
Intel NUC) that stays on and connected to your network.

---

## Step 1 — Choose the computer

Which computers work, and how much memory they need, is listed in
[Quick install](hosting/quick-install.md#before-you-start). On Windows, follow the note at the top of that page first,
then do everything below inside the Ubuntu window it describes.

**Linux:** the curl installer below checks everything first, then offers to install Docker Engine,
Docker Compose V2 and curl through apt, dnf/yum, pacman or zypper after confirmation.
curl (or wget) and tar must already exist to read the questions. It supports x86_64 and aarch64.
It prints the dependency plan before making changes.

**Mac:** a Mac cannot run a SpaceWorks server. Use a Linux computer or a small rented server.

## Step 2 — Run the installer

Open a terminal and paste:

```bash
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

It installs into `/opt/spaceworks` by default. To choose another directory, set it for the `sh`
side of the pipe:

```bash
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | SPACEWORKS_DIR="$HOME/SpaceWorks" sh
```

The installer downloads the newest **tagged GitHub release**
archive—never a moving branch and never a Git clone—and runs that release's `setup.sh`. It checks the
architecture, dependencies, Docker, ports, disk space and install directory before installing a package
or creating the install root.

## Step 3 — Answer the setup questions

The installer asks everything before it installs anything. It shows one summary and continues only after
`Proceed? [Y/n]`. It makes the other passwords and security keys for you.

**The first question is `Use quick setup? [Y/n]`. Press Enter.** Quick setup is right for almost everyone. Press
Enter to accept any suggestion in brackets. It asks:

1. **Website and app, or app only.** Press Enter for the full website.
2. **The web address.** Type your domain, such as `tools.example.org`, and it sets up HTTPS for you. Press Enter to try
   it on this computer only.
3. **The name of your makerspace.**
4. **Which areas you run**, such as Inventory, Machines or Events. You can change these later.
5. **Your timezone.**
6. **Your email.**

Then read the summary and press Enter to start. The exact list is kept in
[Quick install](hosting/quick-install.md#what-it-asks). Your admin username is `admin`, and a strong password is made
for you and saved in a file (see Step 4).

> **Running Events on a public domain?** Quick setup adds a virus scanner when the server has at least 5 GiB of free
> memory. Otherwise it leaves the scanner off and says so. See
> [Turn on the virus scanner later](hosting/quick-install.md#turn-on-the-virus-scanner-later).

### The long way: every question

Answer **n** to quick setup to choose each option yourself. See
[area follow-up questions](#area-follow-up-questions) for every area prompt and default.

| Question | What to type |
|---|---|
| Hosting model | one space, several `/m/<slug>` spaces, a subdomain platform, or the free profile |
| Website here? | yes, or API only (enter your external HTTPS website origins) |
| HTTPS | localhost-only HTTP, automatic Caddy (domain/email), your existing HTTPS proxy, or a [Cloudflare Tunnel](hosting/cloudflare-free.md) |
| File storage | bundled Silo, or your S3 buckets/credentials/public image URL |
| Areas | Inventory, Machines and Reports default yes; Events, Bookings, Membership, Online payments and Chat default no. Each yes immediately asks its settings. |
| Web address people will type | `tools.example.org`, or `localhost` to try it on the same computer (you can [change it later](self-hosting.md#change-the-web-address)) |
| Organization name | your network, university, company or community, e.g. `Riverside Community Trust` (required) |
| Name of your makerspace | e.g. `Riverside Makerspace` |
| Admin login username | `admin` is fine |
| Admin email | your email |
| Admin password | type one, or leave blank and it makes a strong one for you |
| Sign-in choices | Let members use two-step sign-in too [Y/n]; Google, Apple, GitHub, Clerk comma list [google], or `none`; provider keys are entered later in the console |
| File scanning | only with Events and HTTPS: `bundled` (default, 3 GB more memory), `external` or `none` |
| Optional integrations | Stripe secret/webhook keys and currency |
| Automatic deploys | optional GitHub Actions runner; press Enter for No. Linux with systemd only; setup prints the GitHub steps |

Setup creates an organization with that name and links it as the owner of your first makerspace. If you
run only one space, you can type its name here too. The summary shows the organization and the
makerspace it will own. Rerunning setup preserves an existing owner.

When a Super Admin adds another makerspace in the staff console, they must search for and choose an
active organization, or select **New organization** and enter a name (the makerspace name is suggested).
The API and `/control/` also require an owner organization for new makerspaces. Existing spaces with no
owner continue to work; importing a tenant and the development `seed_e2e` command are exceptions.

The summary lists the selected services and whether the runner will be installed, and explains:
"migrate builds the database tables. It runs once and stops. It's required."
"orchestration is a start-up safety check. It runs once and stops. It's required."
Only after confirmation does setup ask silently for the short-lived GitHub registration token and
install a runner, if chosen. Existing-install updates preserve runner registration. See
[runner setup](self-hosting.md#install-the-runner-and-enable-deploys) for the required GitHub variable,
external-contributor approval, Idle/label check and organization runner-group settings. Read
[SECURITY](self-hosting.md#security): Docker access gives the runner effective root control.

Then it pulls the pinned release images and starts everything. **The first time takes a few minutes** —
that's normal. Developers with a full source checkout can explicitly use `bash setup.sh --build`; normal
installs never build Django or Vite locally.

## Step 4 — Open it

When the script finishes it prints `Website:`, `API:` and `Control panel` lines, and then the address to open next. Open
that one in a browser:

- **Staff console** (it ends in `/admin`) — where Space Managers, Inventory Managers,
  Handover staff, and the Super Admin do day-to-day work. The other staff roles use their own areas.
  There are ten built-in roles in all; see [Meet the roles](guide/getting-started.md#5-meet-the-roles).

The Django control plane at `/control/` is for superadmins. Website access is **off by default**;
on supported bundled installs, setup can enable `CONTROL_PLANE_PROXY` to route it and its MFA page
through the website. `CONTROL_PLANE_ALLOW_CIDRS` can limit access to allowed peer IPs/networks
(blank allows any peer; forwarded client-IP headers do not bypass it). With automatic HTTPS,
`CONTROL_PLANE_TUNNEL_PORT` can provide a loopback-only HTTPS listener for an SSH tunnel instead
(Docker Engine 28+). SaaS and API-only behind your own proxy do not offer this switch. Operators can
change these choices later with installer option 6 or `scripts/apply-settings.sh`; see the
[control-plane rules](INVARIANTS.md#container--deployment-invariants).

**Find your admin login.** The last block on screen names your username and the private file that holds the generated
password: `/opt/spaceworks/.spaceworks-bootstrap-credential.json`. Keep the password somewhere safe. You choose your
own password the first time you sign in.

**See what visitors see.** In the staff console, choose **View public page ↗**. It opens your space's public page.

**Copy your keys off the server today.** The last page of setup names three files that exist nowhere else: the
platform key, the restore key and `.env`. If this server dies and you have no copy, nobody can open your backups. Follow
[Copy the keys off the server](hosting/backups.md#copy-the-keys-off-the-server).

## Step 5 — Make it useful

Log into the **staff console** address (`/admin`) and:

1. **Add your inventory** — the tools and equipment people can borrow.
2. **Turn on public visibility** — open **Settings > Space > Profile & location** and tick **Show public inventory**, so
   that your items show on the public page.
3. **Add your team** — create accounts for staff and assign a set of fixed built-in roles.
   Space Manager and Member each stand alone; use built-in Handover for front-desk work.
   After assigning Machine Manager, choose that person's machine types (none means no machines).
4. **Check your areas** — open **Settings > Areas > Areas & add-ons** and turn on what your space uses, such as Machines,
   Events, Bookings, Stocktake or Reports. What is off disappears from the staff and public screens. Its data stays.
5. **(Optional) Email & Telegram alerts** - set your makerspace's email (SMTP) and Telegram bot in
   the staff console's **Integration settings**. These are stored encrypted and never shown again.
6. **(Optional) Decide who hears what** - in **Settings → Notification channels** you can tick which
   kinds of alert go out by email, Telegram, Slack, Mattermost or Discord, choose who receives each
   one, and reword the messages.

   For Slack, turn on **PKCE** in your Slack app (**OAuth & Permissions**, or `pkce_enabled: true` in the
   app manifest) before you press **Install Slack app**, or the install fails at the last step. Slack does
   not let you turn PKCE off again without contacting Slack support. Leave **token rotation** off: an app with
   rotation on is refused at install, because Space Works does not renew a rotating token.

### Who gets told, and where

Out of the box, an alert goes to everyone whose job covers it — a booking alert reaches the people
who manage bookings. You do not have to configure anything for that to work.

If you want something different, three settings do it, all under **Settings → Notification
channels**:

- **Who gets notified** — pick recipients for one kind of alert: a role, one named member, everybody,
  or the person the message is about. Leaving it empty means "notify by role", which is the default.
  Anyone who has turned their own notifications off is never mailed, even if you pick them.
- **Rooms** — if you use Slack, Discord, Mattermost or Telegram, you can have more than one channel.
  Leave a room unrestricted and it hears everything; restrict it to a machine and it hears only that
  machine. Useful when the laser team and the print room are different people.
- **Email templates** — reword any message. Each one shows the details you can drop in (names, times,
  machine, and so on) and previews before you save. There is a reset button if you change your mind.

One rule the system enforces for you: messages written *for a member* ("your booking is confirmed")
only ever go to that member by email or phone, never into a shared chat channel where everyone could
read their name.

---

## Letting people on your network reach it

Plain HTTP trials are restricted to `localhost` or `127.0.0.1` on that computer.
To let people on your LAN reach it, choose automatic HTTPS with Caddy or an existing HTTPS
reverse proxy during setup. Use a DNS name with a browser-trusted certificate, point it at
this server, and open `https://<that-name>/`. LAN IPs and hostnames over plain HTTP are refused:
sign-in cookies and browser security require a secure origin.

For an existing local trial, have someone technical configure the HTTPS domain, trusted origins,
proxy and storage URLs before opening it to the network. See
[self-hosting.md](self-hosting.md#https--security-hardening).

## No spare computer?

You have two good options before giving up:

1. **Partner with another makerspace.** This app can run **many makerspaces on one backend**. If a
   nearby makerspace already runs it on their server, ask them to add yours as another "tenant" —
   you'll get your own catalog, your own web address, and your own admin, all on their shared
   backend. Most makers are glad to help another space, and it's an easy way for them to contribute.
2. **Use a hosted database (Supabase).** If partnering isn't possible, you can host the app on a
   cloud platform and use a free **Supabase** Postgres database. This is more technical — see the
   [hosting overview](deploy/cloud-overview.md) and [Supabase PostgreSQL](supabase-deployment.md).

---

## Everyday operations

- **Start it / after a reboot:** the app starts with Docker. If it does not, run
  `scripts/spaceworks-compose.sh bundled up -d`.
- **Stop it:** `scripts/spaceworks-compose.sh bundled down`
  (your data is safe — it's kept in a database volume).
- **Update to a newer version:** guided installs pin the latest published GitHub release built from `main`.
  The optional server runner deploys the exact main release after images and the GitHub release are
  published. Enable it in your repository with `SPACEWORKS_DEPLOY=true` after applying the required
  [security settings](self-hosting.md#security). Forks use their own release workflow, runner and variable.
  See [Updating](self-hosting.md#updating). Run `bash scripts/update.sh --force`
  to update immediately, optionally adding `--version X.Y.Z-main.<run>.<12-hex sha>`;
  the interactive command also opens the current area menu. The updater backs up
  PostgreSQL and verifies the new release before marking it installed. If the new application fails,
  it automatically returns to the previous retained release. Your `.env` and data are preserved. The
  database snapshot is retained but never restored automatically; forward migrations remain applied.
  The dump does not cover uploaded photos/files; back up object storage separately.
- **Change modules without upgrading:** run `bash scripts/update.sh --modules-only --makerspace <slug>`.
  With several makerspaces, select one slug or explicitly use `--all-makerspaces`; the updater never
  guesses. Use `--modules` to review the area menu during an update, or `--no-module-changes` to update only
  the release. Unticking asks for confirmation and retains all module data; install and update never run
  the separate destructive `purge_module_data` command.

**Paste the installer command again** any time to open a menu: update, change areas, control panel access, outside
services, or go back to the previous release. Pressing Enter changes nothing. Every choice is explained in
[Running it again](hosting/quick-install.md#running-it-again). A folder that is not empty and is not a SpaceWorks
install is refused.

Older installs that already run directly on Windows can still be updated; see the
[Windows support boundary](install-and-update.md#windows-support-boundary).

## Something went wrong?

- **"Docker is not running"** — run `sudo systemctl start docker`, then try again.
- **The page won't load** — give it another minute on first run; image download and startup take time.
- **See what's happening:** run
  `scripts/spaceworks-compose.sh bundled logs backend`.
- Still stuck? Open an issue on GitHub describing what you did and what you saw.

## Area follow-up questions

First, "Enable every area?" [y/N] selects all eight areas when answered yes, while still asking
their normal follow-ups in order. No keeps the individual area questions below. Each yes immediately asks the
applicable follow-ups. Enter accepts the bracketed default. All answers appear in the summary and
private answers file. Areas map to [modules and features](MODULES.md#areas-used-by-setup). An existing events/bookings edition
preselects its corresponding area plus Membership, Online payments and Reports, keeping plans,
checkout and reporting; Inventory and Machines default off. Core, backup, notifications, email and
per-person accounts are always on. Accounts provide self sign-up, password/Google/Apple/GitHub/phone
sign-in and the member area. Membership adds plans, vouching, renewals and the mobile app.

| Area question | Follow-ups in order (defaults) | Editable later |
| --- | --- | --- |
| Use Inventory? [Y/n] | Maximum active loans [0]; outstanding items [0] (zero = unlimited); loan length [7 days]; maximum renewals [1]; renewal length [7 days]; self-checkout [Y/n]; kiosk [Y/n]; deposit mode [none] (`none/fixed/per_product`); fixed amount [0.00] if fixed; late fee/day [0.00]; cap [0.00] (zero = uncapped); fee grace [0 days]; require deposit settlement before issue [y/N] if using deposits; charge currency [usd]; borrow requests [accounts] (with Membership off, any signed-in account may ask) | General / loan policy, Features, loan charges, Borrow request access, Location & hours |
| Use Machines? [Y/n] | Maintenance reminder lead [7 days]; zero turns advance notices off. Who may use a machine is not a setup question: staff [give access](how-to/machine-access.md) later. | Machine-type reminder policy |
| Use Events? [y/N] | New event audience [accounts] (`members/accounts/invite`); ticket currency [usd], reusing the shared charge currency if already answered. Promo codes, ticket types and offline check-in enabled. | Event defaults, each event/series, Location & hours |
| Use Bookings? [y/N] | No numeric follow-up: buffers and cancellation cutoff belong to each bookable resource; there is no space-level default. Recurring bookings enabled. | Bookable resource editor |
| Use Membership? [y/N] | Join mode [approval] (`approval/vouch/open/invite_only/closed`); if vouching: vouches [1], voucher tenure [30 days], pending applicants/voucher [3], vouch validity [30 days], vouches replace staff approval [y/N]; application form [Y/n] (editable question: why join); create first plan [y/N] (skippable); if chosen: name [Standard], interval [monthly] (`monthly/yearly/custom_days`), custom days [30] if applicable, amount [0.00], currency [usd], auto-renew [Y/n]; if renewing: open window [7 days], grace [0 days], retries [0], reminders before [14,7,1], after [none]. If Inventory is on, confirm who can submit requests [members]. | Membership admission and form builder, membership plans, Features |
| Use Online payments? [y/N] | Checkout for chosen domains is enabled; default checkout currency [usd] if no earlier area set it; Stripe keys remain optional integration questions later. Money owed and receipts remain enabled without this area. | Payment settings |
| Use Reports? [Y/n] | Reports and analytics for every installed module, saved views and scheduled exports; no numeric follow-ups. | Reports |
| Use Chat alerts? [y/N] | All five channels enabled and idle until configured; no token/URL questions here. | Integration settings |

Before the area questions, setup asks:

- `Let members turn on two-step sign-in too? [Y/n]` (staff always need it)
- `Which sign-in options besides email + password? Google, Apple, GitHub, Clerk — comma list, or none [google]`

Enter selects Google; `none` selects no built-in provider. OIDC remains configured separately.
Provider keys are entered later in the platform console, never in the installer. These deployment
choices are read-only in `/control/`; change them with `manage.py set_login_methods --mfa on|off
--providers google,apple,github,clerk` (or `--providers none`). Setup applies them only when creating the
platform login-methods row; rerunning setup preserves later changes.

After the area questions:

1. Label this as an organization instead of a makerspace? [y/N]
2. Makerspace IANA timezone [UTC, or the host TZ value], then quiet hours start [22:00] and end [08:00], in the makerspace timezone. Equal times disable the window.
3. Daily digests on by default? [y/N]; if yes, delivery time [08:00]. Members can override this default.
4. File scanning (`bundled/external/none`) [bundled], only with Events and HTTPS. The bundled scanner needs 3 GB more memory.
5. Admin username [admin], email [required], password [auto-generate].
6. Stripe secret/webhook keys [skip] only with Online payments; checkout reuses the shared currency.
7. Optional Linux/systemd runner for automatic deploys [y/N]. The repository is asked only from a source checkout; for a fork, pass `--repo Owner/Repo`.
8. The summary lists areas, all settings and deployment actions, followed by Proceed? [Y/n].

With Membership on, only members can ask to borrow, and setup confirms that. Disable Membership to admit any signed-in
account; personal accounts remain on in setup. A space later run without Member accounts takes
account-less requests confirmed by an email code. Inventory off skips borrowing questions, keeps
the six core modules and hides loans without touching loan/evidence data. Enabling self-checkout or kiosk never bypasses
authentication, eligible-tool checks or evidence requirements.

Only Events (with optional Membership/Payments/Reports/Chat) derives the `events` edition; only
Bookings similarly derives `bookings`. Other combinations derive `makerspace`; the organization
question overrides the label to `organization`, without changing tenancy.

Change areas through installer menu 2/3 or `scripts/update.sh --modules-only`. The menu shows
on/partial/off: numbers toggle, `a` selects all and `n` selects none. It asks settings only for newly
enabled areas, then confirms. `--all-modules` enables every area and every supported feature in it;
existing settings are kept, newly enabled areas get defaults, and `--without` exclusions
still apply. Unavailable modules are reported rather than installed. Optional uninstalls
retain all data; Inventory off disables `loans.enabled`, and Membership off keeps personal accounts.
Automation can select an exact set using
`--areas=inventory,machines`, or retain the existing `--all-modules`, `--without=...`,
`--makerspace`, `--all-makerspaces` and `--confirm-removals` flags.
