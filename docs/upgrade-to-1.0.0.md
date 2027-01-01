# Upgrade to SpaceWorks 1.0.0

This guide covers updating to 1.0.0 from a published 0.9.x installation (0.9.0, 0.9.1, 0.9.2 or 0.9.3), and from a local build of the unpublished 0.11.0 candidate. There is no published 0.10 or 0.11 release. Use the published immutable 1.0.0 release tag once it exists; a dev branch or an unpublished candidate is not an installable release identifier.

> **Automatic deploys on a 0.9.x server.** The release workflow does not move a 0.9.x server to 1.0.0 by itself: it skips
> the server and names the installer to use. Pause automatic deploys anyway, so that nothing else starts while you work: on
> GitHub open your repository's **Settings, Secrets and variables, Actions, Variables** and set `SPACEWORKS_DEPLOY` to
> `false`. Set it back to `true` after you have checked the upgraded server. Later releases then deploy by themselves again.

## Before updating

These steps are for a server that was set up with the installer. Run the commands on the server unless a step says
otherwise. Plan at least an hour in which nobody uses the site.

1. **Pause automatic deploys** (above), and write down the release you have:

   ```bash
   cd /opt/spaceworks
   cat .spaceworks-version
   ```

   **You should see** something like `0.9.3-main.29.c1f9518a5eed`.

2. **Still on the all-in-one container?** `bash scripts/spaceworks-compose.sh bundled ps` then lists a container
   named `app`. Follow [moving off a single-box install](update-recovery.md#moving-off-a-single-box-install) first.

3. **Stop the app, so that nothing changes while you copy.** The site is offline from here until the update is done:

   ```bash
   bash scripts/spaceworks-compose.sh bundled stop backend worker beat live
   ```

4. **Copy the settings, the database and the uploaded files** into one folder:

   ```bash
   mkdir -m 700 ~/spaceworks-before-1.0.0
   cp .env .spaceworks-version ~/spaceworks-before-1.0.0/
   bash scripts/spaceworks-compose.sh bundled exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > ~/spaceworks-before-1.0.0/database.sql
   bash scripts/spaceworks-compose.sh bundled cp minio:/data ~/spaceworks-before-1.0.0/uploads
   tail -n 5 ~/spaceworks-before-1.0.0/database.sql
   du -sh ~/spaceworks-before-1.0.0/uploads
   ```

   **You should see** the line `PostgreSQL database dump complete`, and a size that fits the photos and files of your
   site. If one is missing, stop here. With outside storage or an outside database, make that copy with your provider.

5. **Take the folder off the server.** On your own computer:

   ```bash
   scp -r you@your-server:spaceworks-before-1.0.0 .
   ```

   It holds your keys and everyone's data. Keep it private. Without `.env`, private fields in the database cannot be read.

The installer also saves the database and the settings by itself, in `/opt/spaceworks/backups`. It does **not** save the
uploaded files, and its copies stay on the same server. That is why you make your own. The pages about backups in this
documentation describe 1.0.0; a 0.9.x server does not have those screens and commands yet.

6. **Preview the new staff roles.** Every 0.9.x server needs the
   [fixed-role preview](update-recovery.md#fixed-role-upgrade-2026-10-16). It shows what each person may do after the
   update and names every notification rule that would stop it. Its last step is the update itself.
7. A site with a very large audit log needs more time for one new index (see [new migrations](#new-migrations)).

8. **A server that ran a test version of 1.0.0 before, with IP rules: look at them now.** 0.9.x has no IP rules, so skip
   this on a 0.9.x server. See [IP rules that start to work](#ip-rules-that-start-to-work).

### IP rules that start to work

An IP rule could be saved in the long form `::ffff:203.0.113.0/120`. Such a rule looked active and never matched anyone.
From 1.0.0 it works like the rule `203.0.113.0/24`, as it was meant to: a **deny** rule starts to block sign-ins from
that network, and an **allow** rule starts to lift the limits for it. Other rules do not change.

- **See them before the update.** In the install folder, list the rules and look for `::ffff:`:

  ```bash
  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --list
  ```

  The [fixed-role preview](update-recovery.md#fixed-role-upgrade-2026-10-16) names the deny rules among them too, as
  `check before upgrading: IP rule`. Delete a rule that you do not want in the staff console under
  **Platform security > IP access**.
- **During the update** the migration prints one line for each rule that starts to work, and the audit log gets the entry
  "Platform IP rule saved". A deny rule that covers the address a superadmin last signed in to `/control/` from (sign-ins
  of the last 30 days) stays switched off: its end date is set to the time of the update, and the line starts with
  `WARNING IP rule`. An address from longer ago is not known, so check the list yourself.
- **You cannot sign in after the update?** On the server, list the rules, then allow your own address. An allow rule is
  stronger than every deny rule:

  ```bash
  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --list
  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py login_security --allow 203.0.113.7
  ```

## Apply the published release

**From 0.9.x, use only the one-line installer.** Run it on the server and choose **1) Update to this release**:

```bash
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

**It was interrupted?** Run the same command again. It goes on where it stopped; see
[An update that was interrupted](update-recovery.md#an-update-that-was-interrupted).

**The settings changed since they were last applied?** The update stops before it changes anything and prints the command
to run. It prints the full command for 0.9.x, which has no `apply-settings.sh`. Then run the installer again.

**Memory and time for the database step.** The update runs one short-lived `migrate` container that now may use 2048 MB
(it was 768 MB). If your `.env` sets `SPACEWORKS_MIGRATION_MEM_LIMIT` lower than `2048m`, remove that line or raise it.
The server needs at least 2 GB of RAM plus 2 GB of swap; 4 GB is recommended. The website, API and background jobs start
only when this step has finished. Expect about half an hour for this step, and up to an hour on a small server; until it
ends the page may load, but nothing on it works. **Do not interrupt it:** do not press Ctrl+C, and on SSH run the installer
inside `tmux` or `screen`, so that a lost connection does not stop it. If it was interrupted, run the same command again;
the site stays closed until it has finished. If it is stopped for lack of memory
(exit code 137), the installer names the setting to raise; then run the same command again.

**Make a new backup right after the update.** A whole-server backup from 0.9.x cannot be restored on 1.0.0 or newer. In
the staff console open **Platform > Data & recovery > Backup & restore**, choose **Whole platform**, press **Create full
deployment archive** and download it. Then
[copy the keys off the server](hosting/backups.md#copy-the-keys-off-the-server). Keep `spaceworks-before-1.0.0` until you
have both. More in [A backup from 0.9.x](runbooks/restore.md#a-backup-from-09x).

Do not run the `scripts/update.sh` that is on a 0.9.x server for this step. It would start the new release with the old
server files around it. The installer brings the new files first. The steps are the same for 0.9.0, 0.9.1, 0.9.2 and 0.9.3; the release gates rehearse the update from 0.9.2 and 0.9.3 only.

**From 1.0.0 onwards** you can also use the installed updater, with an exact published release if you want one:

```bash
bash scripts/update.sh --version 1.0.0-main.<run>.<sha>
```

Keep the documented cloud or Helm procedure for that deployment shape. The standard wrapper preserves fork overrides while migrating the upstream repository and default images from SpaceWorks-HQ to SpaceWorks-Labs.

The updater backs up the active database, stops local application writers, runs migrations and checks readiness before reopening. Inspect failed run-once services before retrying. Do not treat a backend restart or a source build as a verified published-image update.

## From 0.9.x

Every change prepared for the 0.11.0 candidate arrives in this update. Read [Upgrade to the 0.11.0 candidate](upgrade-to-0.11.0.md#review-changed-behavior-and-settings) for the changed behaviour and settings: the separate Inventory page, light mode default, public-stat settings, account-owned histories, Shop return window, independent credential switches, QR revocation, asset-unit generation, card templates, the retired Check-In integration, backup compatibility seams and the server-only control plane. Then review the 1.0.0 changes below.

The account split carries the fixed-role conversion's staff roles and machine-type assignments onto staff memberships on the same accounts. The migration logs each missing, out-of-scope or incompatible grant by ID. The fixed-role preview and its required corrections still apply before upgrading.

### What the update changes in old records by itself

Before it stops the app, the updater names these if your server has them. Nothing here needs an action from you first.

- **Two places for one person at one event.** 0.9.x let someone register again after being marked attended. The update
  keeps one place and cancels the other: a paid place is kept before an unpaid one, then the attended one. The unpaid
  charge of the cancelled place is cancelled; money paid on an open checkout page after that is flagged to staff as a
  late payment. If both places were paid, the update opens a full refund case for the cancelled one; staff approve or
  decline it, and nothing is paid back by itself. These cases are made without an audit log entry or a notice, so look
  in the refund queue after the update.
  Certificates and check-in times stay on the record, but a cancelled place no longer shows as attended. At its end the
  updater prints a `SpaceWorks pre-1.0 repair:` line with the number of each cancelled registration, charge and refund
  case.
- **Records of per-space parts in old backup archives.** Those parts are inside the one encrypted archive file. Their
  records leave the server's list; no backup file is changed, and each archive is still deleted as a whole when it
  expires. Like every whole-server backup from 0.9.x, it cannot be restored on 1.0.0 (see
  [A backup from 0.9.x](runbooks/restore.md#a-backup-from-09x)).

A backup that is being built while the update runs fails and can be started again afterwards.

The update still stops before closing the app for a notification rule that sends to a custom role, and for two approved
apps for the whole server on one platform: it names them and says what to change.

### Find applications that 0.9.x closed by mistake

In 0.9.0 to 0.9.3, making one person a member could also mark another person's open application as joined. This happened when the other application had no email address (walk-in people often have none), or still carried an address that now belongs to the new member. No membership was created for the wrongly closed applicant, and no access was given to anyone.

This check only reads. The result lists names, email addresses and phone numbers, so look at it on your own server and do not send it to anyone who may not see them.

**1. Open the database.** On a server installed with the installer (Docker Compose with its own database), go to the SpaceWorks install folder and run:

```bash
bash scripts/spaceworks-compose.sh bundled exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

If your database is somewhere else (a cloud or managed database, or Helm), there is no `db` service to open. Use your database provider's SQL console, or `psql` with the database owner's connection details. The application's own login is not enough after the upgrade: it shows no rows.

**2. Paste the query.** Copy all of it, including the final `;`, and press Enter.

```sql
SELECT s.name AS space, a.created_at AS marked_joined_at, r.id AS application_number,
       COALESCE(NULLIF(u.display_name, ''), u.username) AS applicant_name,
       COALESCE(NULLIF(u.email, ''), r.invite_email) AS applicant_email,
       u.phone AS applicant_phone,
       own.status AS applicant_membership_now,
       r.admission_payment_id AS charge_number,
       COALESCE(NULLIF(n.display_name, ''), n.username) AS member_added_name,
       n.email AS member_added_email
FROM audit_auditlog a
JOIN makerspaces_membershiprequest r
  ON a.target_type = 'makerspaces.membershiprequest' AND a.target_id = r.id::text
JOIN makerspaces_makerspace s ON s.id = r.makerspace_id
JOIN makerspaces_makerspacemembership m ON m.id = (a.meta->>'membership_id')::bigint
JOIN accounts_user n ON n.id = m.user_id
LEFT JOIN accounts_user u ON u.id = r.user_id
LEFT JOIN makerspaces_makerspacemembership own
  ON own.makerspace_id = r.makerspace_id AND own.user_id = r.user_id
WHERE a.action = 'membership.request_activated'
  AND r.user_id IS DISTINCT FROM m.user_id
  AND NOT (r.user_id IS NULL AND r.invite_email <> '')
ORDER BY s.name, a.created_at;
```

**If you run it after the upgrade,** find the line `ON own.makerspace_id = r.makerspace_id AND own.user_id = r.user_id` and add `AND own.track = 'member'` to the end of it, before you paste. Without it, a person who is also staff appears twice and can show their staff status. Do not add it before the upgrade: the column does not exist yet and the query stops with an error.

**3. Close the database.** If the list is long, press `q` to leave the pages. Then type `\q` and press Enter.

**4. Read the result.** `(0 rows)` means there is nothing to do. Otherwise, each line is one application. `applicant_name`, `applicant_email` and `applicant_phone` are the person who was wrongly marked as joined (a walk-in may have only a name). `member_added_name` is the person who really was added: their membership is correct and needs no change. Look at `applicant_membership_now`:

| `applicant_membership_now` | What it means | What to do |
|---|---|---|
| `active` | The person has joined since. | Nothing. |
| empty | They asked to join and never did. | Contact them. They can apply again, or your desk can add them again (this makes a new walk-in record). The old application does not block a new one and keeps their earlier answers. |
| `revoked` | The space ended a membership of this person. | **Do not add them back** and do not invite them unless someone who may decide about members chooses to. Ask why the membership ended first. |

If `charge_number` is filled, check that charge in the space's payment records, because it may still be waiting to be paid.

Leave the old applications and audit entries as they are; do not edit the database. If two accounts of one person were merged, a line can be a false alarm.

### Passwords set by a manager

Before 1.0.0 a space manager could set or see the password of a member. Now only the owner of an account knows its password. Migration `accounts.0076` therefore ends every password that a manager set and the owner has not clearly replaced since, together with the sessions and devices of that account.

- **What people see.** Their old password no longer works. They choose **Forgot password?** on the sign-in page and set a new one. Anyone with a confirmed e-mail address also gets the usual "Your password was changed" mail. Other ways to sign in still work.
- **Who is not affected.** People who set a new password from a reset e-mail, whose password the platform administrator set with the reset button, or who signed up themselves. A password change inside the app counts only for accounts the same manager created, and only if that manager did not reset the password again after the owner had changed it. On other accounts the audit log cannot show who made the change.
- **If your server cannot send mail**, help everybody on the list: the migration prints the ids of all ended accounts. In the audit log of the control panel, filter by "Account credentials revoked" to see them later. A person only sees the ordinary "wrong password" answer and gets no reason.
- **What you do.** The migration also names the accounts that need you in any case: they have no e-mail address, or a new way to sign in was added after the manager set the password. Check with the person, then set a new password for them in the control panel, which is off until you [open it](self-hosting.md#reaching-the-control-plane). The same accounts have the audit entry "Account credentials revoked" with the reason `upgrade.manager_password_ask_admin`.
- **The only platform administrator is never locked out.** If this applies to that account, the migration prints a warning and leaves the password. Change it yourself right away.

## From a 0.11.0 candidate build

A candidate build was never a published tag, so the updater cannot select it as the installed release. Treat it as a source build: back up, then update to the published 1.0.0 tag. Only the migrations listed below are new relative to the candidate tree.

If your server already had refund cases before this update, missed cases from the seven days before it can arrive
together, so the refund queue may be longer than usual once. A server updated from 0.9.x does not look back before the
update. A space without a refund policy gets no case for a place that staff rejected or cancelled before the update.

## Review changed behavior and settings

**Protected-data encryption is off unless you turn it on** (`PII_ENCRYPTION_ENABLED`, default `False`). Without it the
server cannot collect ages: events that already ask for an age keep taking registrations without that question, and
staff are told so on the form. Turning encryption on takes planned steps; see [protected-data
encryption](scoped-pii-encryption.md).

**Refunds are checked again in the background.** When a cancelled or rejected event place, pass or prepaid machine job
should have led to a refund decision but that step failed, SpaceWorks finds it within about an hour and adds it to your
refund queue. It does not send money back by itself. Finance staff are told when a refund needs checking. A refund the
payment provider has still not confirmed after 30 days stays shown as pending and is asked about once a week; check it
with the provider. It cannot be marked as settled by hand.

**Without a refund policy, a paid event place that staff reject or cancel now opens a refund case** for the full remaining
amount, and staff approve or decline it. This holds for decisions made with 1.0.0 or later. Places rejected or cancelled
before stay as they are and get no case. Where money is still owed, open **Payments**, find the paid charge, open the menu at
the end of its row and press **Refund**. A charge paid online is refunded through the payment provider. For a charge paid
offline, give the money back first; the same **Refund** button then records how and when it was returned. A person who
cancels their own place still opens no case without a policy.

**Venue fees that were never raised are named after the update.** For events that are already over, event staff get one
notice for each such fee, or one summary with the number and total when a space has more than five.

**A charge kept for a rejected or waiting-listed registration cannot be paid** until the person has a place again.

**A machine start pressed before a stop is refused** when it arrives after it. Reload console pages that were open
during the update. Scripts and apps of your own are protected only if they send `after_stop`; see [a start behind a
stop](device-adapters/api.md#a-start-behind-a-stop-after_stop).

**A tagged-out machine now refuses starts from the console too.** Power on, Resume and sending a job answer "tagged
out", and tagging a machine out cancels the starts and jobs still waiting for it. Before, only sessions and bookings
were refused. A tag-out does not prove the machine is off; check it, and an adapter without a connection may
still let people in from its offline list until that list expires. See [a tagged-out
machine](device-adapters/api.md#a-tagged-out-machine).

**Machine operators: assignments count again.** A staff account that is not also a member of the space can be a machine
operator. An operator assignment such an account already had was ignored before; after the update it counts again. Look
through the operators of each machine and remove the ones you do not want.

**Settings that choose a key must be in `.env`.** Setup, updates and the other host scripts stop before they start
anything when the shell has one of the key-broker or backup-recipient settings and `.env` does not have the same value.
Setup and updates also stop when only the running app has it. The message names the setting, never its value. Write the
value into `.env`, or remove it from the shell if this server does not use it, and run the command again. The steps are
in [a setting that only the app has](update-recovery.md#a-setting-that-only-the-app-has).

**Mail server on port 465.** EMAIL_USE_SSL is now honoured for a mail server on port 465 (or 2465): set EMAIL_USE_SSL=True and EMAIL_USE_TLS=False. On any other port, or with EMAIL_USE_TLS=True, the setting stays without effect, mail goes out as before and a warning says what to set.

**Some e-mails are now sent without being switched on.** A person is mailed about their own money, claim, guardian
consent and ID card while the space has chosen nothing for that kind of notice. This needs working e-mail and the e-mail
module. Your notification settings say which messages these are, and you can switch them off there.

**Evidence photos of an archived space do not expire.** An archived space does not stop the photo clean-up of the other
spaces.

**Do you use waivers?** An accepted request is now checked against your current waiver when staff hand the item over. After
you publish a new waiver, ask members with an open request to accept it, in the app or on paper at the desk.

**Issuing an accepted request checks the borrower again,** the same way a direct handout does: a revoked, paused or
lapsed membership, the minor and guardian rules, eligibility for the item and archived items stop it. Returns are never
stopped. A handover that already happened at an offline station is recorded when the station syncs, and the audit log
names the rules it did not meet.

**Large requests (API clients and integrations).** A request to the app is at most 1 MiB. Only the upload routes take
up to 10 MiB. Anything larger is answered `413 request_too_large`, so split large imports and posts.

**Do you plan to move a space to another server?** Turn on encryption of personal data on both servers first; [the
steps](scoped-pii-encryption.md#turn-it-on-for-a-server-that-already-runs) take time. The [known
limits](release-1.0.0.md#known-limits) say what does not work during a move.

**Known limits.** A server without encryption of personal data cannot move a space, and a whole-server backup from 0.9.x
cannot be restored on 1.0.0. Event card mails go out at most 50 every 15 minutes, shared by all events. The [release
notes](release-1.0.0.md#known-limits) have the full list.

- A prepaid machine job that finished below its quote should open a refund case for the difference. If that step fails it
  is not tried again, so compare quote and final price and refund by hand where needed.
- After a registration is rejected, a payment sheet already open in the phone app can still be paid. Money that arrives
  more than seven days after the rejection, there or on a payment page the provider would not close, is recorded without
  a refund case.

**Automatic backups that are off are reported.** If you have not turned on automatic backups, the superadmins get one mail
about it, and another every 30 days. Turn them on under **Backup & restore**. If you back the server up another way, set
`BACKUPS_TAKEN_ELSEWHERE=true` in `.env` and run `bash scripts/apply-settings.sh`.

**Prices quoted before a currency change** are not charged as the same number in the new currency: the event
roster shows them and staff enter the price again, and nothing is charged until then. This covers changes made after
the update only: the update marks every older quote with the present currency, so if the space changed currency before
it, check waiting registrations that have a price before you approve them.

- Loans can carry an event and/or booking context, and staff can manage published equipment kits. Existing loans stay ordinary (no context) until staff add one. See [equipment loan context](equipment-contexts.md) and [equipment kits](equipment-kits.md).
- An event linked to a room booking has no event venue fee: the booking owns the single room charge. Linking is refused while an event venue fee is configured or has payment history, so review such events before linking.
- The staff console previews the booking price and sends its `price_confirmation` on single-booking create; a stale confirmation is refused with `price_changed` before anything is written. The field is optional on the single-booking create API, so existing integrations keep working; a booking replacement always goes through a staff price confirmation.
- Queue estimates now apply the maintenance lockout rule. Machines with overdue blocking maintenance stop appearing available in the queue.
- Revoking a person's authentication also ends their personal access tokens and disconnects their OAuth app connections. Revoked API integrations must be reconnected.
- Direct-room notification delivery fails closed when its lookup errors: that room delivery is not sent, while independent email delivery stays eligible.
- After the release is healthy, `scripts/update.sh` reconciles storage usage for every eligible makerspace. If storage cannot be read or evidence cleanup is in progress, the command leaves that space unchanged and completes the others. The updater records `.spaceworks-storage-recomputed-0.12.0` only after every eligible space succeeds. Rerunning the updater retries incomplete reconciliation, including on the same release. On cloud, Helm and managed deployments, run `python manage.py recompute_storage` after migrations and retry it if it exits with an error.
- **Certifications are gone.** Migration `machines.0040` converts them to machine access grants and opens ungated machines to all members; read [Give members machine access](how-to/machine-access.md#what-happened-to-certifications-on-upgrade) and check the machines you expect to stay restricted afterwards. The old certification routes answer `410`.
- **Profiles and usernames.** Per-space profiles are merged into one account profile (`makerspaces.0152`, `0153`) and older accounts are asked to choose a username on next sign-in. Before that, `scripts/update.sh` runs `python manage.py claim_default_handles` once (marker file `.spaceworks-handles-claimed-0.12.0`): every existing account whose username is a valid, free handle gets it, so most people never see the step. It is idempotent and only warns on failure. Cloud, Helm and managed deployments run it once after the migrate step, like `recompute_storage`. See [the profile guide](how-to/member-profile.md).
- **Printing is part of Machine service.** The separate `printing` module ("a 3D print queue") is retired: Machine service handles service requests for every machine type, and the 3D print queue is one machine type inside it. Migration `makerspaces.0154_retire_printing_module` keeps Machine service on for every space that had printing on, removes the stored `printing` key and writes one `makerspace.module_retired` audit row per space; it is reversible. A space with Machine service on but printing off now also offers the public print form, print tracker and filament-pool choice, so check the 3D printer queues you publish. The `print` limit, the printer service report, print notifications and the `printing_requests` workflow all moved to Machine service. Anything that still says `printing` (an older backup or tenant dump, a hosting plan, an API client, `install_module printing`) is read as `machine_service`; `uninstall_module printing` is refused (uninstall `machine_service` instead) and `update.sh --without=printing` changes nothing. `/features/printing` redirects to `/features/machine-service`.
- **Public print form.** A space with Machine service on (including every space that had printing on) offers the public 3D print form, print tracker and filament-pool choice. Check which printer queues you want published before reopening.
- **Consumable profiles.** `machines.0041` to `0043` create per-machine-type consumable profiles from each space's existing consumables, without changing any price, and add per-type booking defaults, training notes and documents. Review each machine type under **Machines, Types** after the update ([guide](how-to/machine-consumables.md)).
- **Machine use for an event** has no switch; it is always available on sessions and service requests ([guide](how-to/machine-use-for-events.md)).
- **Anthias players and private addresses.** A player on a private network address is allowed by default on a self-hosted install and refused by default when `SPACEWORKS_DEPLOYMENT_MODE=managed`. Set `ANTHIAS_ALLOW_PRIVATE_HOSTS` to change either. The server's own service networks and cloud metadata addresses are always refused; add more ranges with `OUTBOUND_BLOCKED_NETWORKS`. Changing a player's address now clears its stored password. Webhook, Anthias and image-adapter calls are pinned to the address that was checked.
- **German.** The app can now be used in German. Every space keeps English as its default until a Space Manager changes **Default language** in **Settings**. Anyone can choose German in the language menu. The browser's own language does not change the screens. Text with no German yet shows in English.
- **Display screens.** A screen sends its secret in an `Authorization: Display <secret>` header to `/api/v1/space-displays/state/`. The old path-secret route still answers, is marked deprecated and is blanked out of access logs; it will be removed later. If you cannot trust past access logs, press **New address** on link screens or unpair and pair code screens ([guide](how-to/display-screens.md#if-your-server-logs-are-older-than-release-100)).
- **Rate limits.** Every route without its own limit now has a deployment-wide ceiling (`THROTTLE_DEPLOYMENT_ANON` 600/min per client, `THROTTLE_DEPLOYMENT_USER` 1200/min per account, `THROTTLE_DEPLOYMENT_DEVICE` 600/min per device). Profile lookups, username checks, display claims, Anthias tests, adapter calls and camera watch have their own scopes; see [new environment variables](#new-environment-variables). A busy integration or a kiosk fleet behind one address may need a higher value; a platform operator can also override a rate in the console. Behind a reverse proxy, set `TRUSTED_PROXY_COUNT` correctly so limits key on the real client address.
- **Redis.** Bundled Redis stays the default (external Redis and the opt-in "no Redis, cron mode" choice are unchanged). The bundled image is pinned (`REDIS_IMAGE_TAG`, default `7.4.11-alpine`, was an unpinned `redis:7-alpine`), runs with append-only persistence on a new `redis_data` volume and has a memory cap (`REDIS_MAXMEMORY`, default `512mb`, `volatile-lru`). On upgrade that volume starts empty, so jobs still queued in Redis at that moment are not carried over; the updater stops services first, so queues are normally empty. If Redis is unreachable the API stays up (rate limits fall back to per-process counters) while single-use security checks answer 503 with `Retry-After`. `rediss://` now verifies certificates. See [Redis](architecture/redis.md).
- **Card photos and the background eraser.** `card_designs.0013` stores the eraser notice version and members' opt-outs. Members who opt out are never sent to the removal service. Member-card photos are accepted up to 8 MB (a larger file is refused before upload) and are re-encoded with location data removed. Where the eraser can run, the public privacy page shows the notice.
- **Why a member card was revoked.** The reason is now chosen from a fixed list. Words that staff typed as the reason in 0.9.x move to the staff note, and the reason becomes "Other reason". Staff who may manage member cards read the note in the list of revoked cards; the card holder never sees it. An API client that sends its own words as `reason` gets `other`; send the words in `note`.

  **The update prints that some revoked member cards keep the typed reason as it was?** The encryption key or the key
  service did not work at that moment. When it works again, run this. It moves the kept reasons to the encrypted staff
  note, and it is safe to run again:

  ```bash
  bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py finish_card_reasons
  ```

- **ID cards of deleted accounts.** Accounts deleted before this release could leave a name, photo or card files on ID cards. `scripts/update.sh` runs `python manage.py erase_purged_card_details` after the migrate step, archived spaces included. It is safe to run again, prints only counts, and exits with an error if a space could not be cleaned yet; run it again then. Cloud, Helm and managed deployments run it once after migrations. A card with no account (imported or added by staff) is erased by staff with **Erase personal details** in the programme's member list.
- **Restoring an older backup undoes erasures.** A whole-server backup made before an erasure brings the erased details back, for deleted accounts and for imported cards that staff erased. After restoring one, repeat those erasures: run `erase_purged_card_details` for accounts that are still marked deleted in the restored data, delete again any account that was deleted after the backup was made, and use **Erase personal details** again on those cards. Keep a list of erasure requests outside the backed-up system so you know which to repeat.
- **Adapter PIN for `card_qr`.** An adapter credential check with a member card QR now also needs the member's PIN (`pin_required` otherwise), and a public card verification link is never accepted as a credential. All member-level failures answer the same `unknown_credential`, and each device and space has a budget of failed attempts per 15 minutes. Update any adapter that sent a card QR alone.
- **Bridges already in use: update them before you rely on a stop.** Nothing changes on the wire for the old commands, but a bridge written for an earlier version gets these things wrong until its maker updates it (see [Build an adapter](device-adapters/build-an-adapter.md)):
  - The `aim` and `jog` commands now carry `duration_seconds`, and a pointer that can only be calibrated receives a new `locate.calibrate` command, `clear`. A bridge that refuses fields it does not know refuses those moves: the pointer stays still and the calibration screen says "The bridge refused this move" with the bridge's code. A bridge that ignores the field moves, but keeps its light on without a time limit. A bridge that does not know `clear` keeps the light on, and the screen warns that the pointer may still be on.
  - After somebody pressed stop, an answer about an older command or job is refused with `409 command_superseded` instead of `404`. A bridge that does not know this code may ask for its next command, the stop, as late as five minutes later, and may leave a job running that it started just before. An updated bridge stops that job and leases again at once.
  - The screen says "stopped" only when the bridge answers `succeeded`. A bridge that answers nothing within 30 seconds gives the warning that the machine may still be on, also when it did stop. A bridge that answers `succeeded` to a command it does not know makes the screen say "stopped" wrongly.
  - Until a bridge is updated, use the machine's own stop button or power switch when it matters.
- **Adapter logs are append-only in the database** (`devices.0013`), and adapter-reported session minutes are capped at the session's real elapsed time, with outliers flagged for staff.
- **Machine access grants belong to one space.** A grant's machine type is resolved per space and the built-in types can be granted; the upgrade conversion handles both.
- **Profiles.** Minors' profiles are visible only within their own spaces, platform-wide profile reads and username checks are throttled, and a handle release cooldown only blocks changing the handle. The member data export now includes the profile.
- **Eraser, certificates and templates.** `CERTIFICATE_SHARED_RENDERER` stays off by default and is pinned per certificate.
- **Sign-in guards.** Removing the last passkey, phone or social sign-in is refused; a linked identity provider's slug and issuer are locked. See [Sign-in methods](guide/sign-in-methods.md).
- **Stripe webhook events.** In the Stripe dashboard, add `checkout.session.async_payment_succeeded` and `checkout.session.async_payment_failed` to every Stripe webhook endpoint this install uses (each space's, Connect, and hosting). The full list is under [Webhook events](payment-billing.md#webhook-events). Hosting invoice payment also needs the webhook signing secret saved: without it no payment page opens.
- **Money owed is recorded without the Payments module.** Existing spaces keep their `charges.*` switches; a space with Payments off now records and settles debts by hand (a settlement receipt is required) instead of recording nothing. A debt with no gateway is stamped unclaimed and claimed by the first checkout that reaches a provider.
- **Notification settings.** Quiet hours and per-event choices are per member and empty after the upgrade. The failure-alert cooldown (default 6 hours) and escalation (default 24 hours), operational wording and quota-summary recipients are platform operator settings in the staff console under **Platform settings > Email**; no environment variable sets them. Security mail is always sent.
- **Changing a minor's record (API clients).** `POST /api/v1/admin/makerspaces/<id>/minors` used to overwrite the record of a person who had one. Without `record_version` it now only creates and answers `409 minor_already_recorded` with the `current` record; to change a record, send the `record_version` of the row you read. Removing the guardian (`remove_guardian`) needs no version.
- **Daily counters change day.** Guest-pass and machine-service-submission daily limits now reset at local midnight in each space's timezone. A space far from UTC will see its counters reset at a different hour.
- **Times in mails and chat messages.** Times in your own mail and chat templates are now on your space's clock and name the time zone. If you typed a zone name after a time yourself, such as `(UTC)`, remove it.
- **Input size limits (API clients).** Every writable API field is now bounded by its database column or stored data, and over-long input is refused with `400`. Third-party API clients that sent very large values before may now be rejected: JSON/dict child values over 50,000 characters, member-import strings over 100,000, editable descriptions over 20,000, maintenance summaries over 10,000, `asset_qr_payloads` over 2,000, re-authentication passwords over 4,096, the backup-recovery `acknowledgement` over 1,000. Normal use is unaffected; check any bulk import or integration that posts large free text.
- **Switched-off answers.** Clients that matched the Shop's `shop_closed` or `feature_off` bodies must match `module_disabled` / `feature_disabled` (`404`); staff of a space whose module is off get that `404` instead of `403`.
- **Fixed-date ID cards expire at the end of the space's day.** A programme with a fixed last-valid date now ends at the last moment of that date in the space's timezone (it used to be the last moment in UTC). New approvals and renewals use the new rule; cards already issued keep their stored expiry until they are renewed, so a space far from UTC may see an older card end hours earlier or later than the date on the programme.
- **Money that nobody can pay is not counted as owed.** A charge left open for a cancelled booking or registration, a person without a place, an ended membership or a closed application no longer adds to outstanding amounts, so these figures can be lower after the update; the charge stays under all payments, where staff can waive it or record money already received.
- **Report windows.** Reports and exports count days in each space's timezone, and a rolling window ending mid-day includes that day; totals can differ by a day at the edges from earlier builds.
- **Events refusals.** Events routes now answer `403 permission_denied` to event-addressed staff without standing, and an internal `500 events_admission_required` if code ever reaches personal data outside its admission.
- **Superadmin two-step sign-in is optional.** It no longer blocks `/control/` for a superadmin who has not enrolled. Platform `mfa_enabled` defaults on. To change the install-time choices later, run `bash scripts/spaceworks-compose.sh bundled run --rm --no-deps backend --role management python manage.py set_login_methods --mfa on|off --providers google,apple,github,clerk`.
- **GitHub sign-in is off until configured.** A new provider flag defaults on, but sign-in shows only when the platform GitHub client ID and secret are set in the console. It never signs staff in.
- **Control-plane web access.** Rerun the installer and choose option 6, or run `bash scripts/control-plane-settings.sh`, to turn the opt-in `/control/` route and SSH-tunnel listener on or off; a failed change restores `.env`.
- **Native apps** are distributed through GitHub Releases only.
- **Front page.** `HUB_LANDING_ENABLED` defaults to on. A space that wants its own home at `/` sets it to `False` (`bash scripts/apply-settings.sh --landing off`).
- **Device adapters, the background eraser and bulk photo upload** are off until their switches are on. No request to the app is larger than 10 MiB, so a reverse proxy of your own needs no special rule for this route; see [Remove card photo backgrounds](how-to/background-eraser.md).
- No new operator setting is required. Optional device-adapter settings are in the [environment reference](environment-reference-delivery.md#device-adapters).

## New migrations

New relative to the 0.11.0 candidate tree (the state at the 0.11.0 notes commit); `python manage.py showmigrations` lists them in order:

| App | Migrations | Notes |
| --- | --- | --- |
| `accounts` | `0058` to `0080` (23 migrations, from `0058_oidc_attempt_next_path`) | OIDC next path, staff invitation machine ids, the requested username on an email challenge, web session activity days, device-grant passkey sign-in, restricted-member device grants, security alert delivery, optional notice events; hosted sign-in providers and Clerk (`0066`, `0068`), account profile photo and its consent language (`0067`, `0071`), fixed-role grants from 0.9.x restored (`0069`), staff invitations (`0070`, `0073`), a pause after failed second steps (`0072`), e-mail change alert (`0074`), IP rules in their short form (`0075`, see [above](#ip-rules-that-start-to-work)), passwords set by a manager end (`0076`, see [above](#passwords-set-by-a-manager)), a walk-in address is only a contact (`0077`), defaults that let the previous release write during a rollback (`0078`) and the reminder after a superadmin recovery (`0079`); defaults that let the previous release write during a rollback (`0080`). |
| `analytics` | `0002` to `0003` (2 migrations, from `0002_telemetry_config`) | Web telemetry configuration; Grafana connection. |
| `audit` | `0011` to `0012` (2 migrations, from `0011_venue_fee_payment_index`) | **0011 is non-atomic** (`CREATE INDEX CONCURRENTLY`) and can run again after a stop; existing audit rows are not rewritten. A named outcome for an audit check whose requester lost access (`0012`). |
| `backup` | `0040` to `0046` (7 migrations, from `0040_space_restore_insert_guards`) | Database guards that let a one-space restore put back closed and merged history (`0040`, `0043`), offsite copies kept for another check (`0041`), when the key files were copied off the server (`0042`), and the files a one-space restore still has to delete (`0044`); defaults that let the previous release write during a rollback (`0045`); how many files the backup behind an offsite copy lacks (`0046`: one new column with the value 0, which is right for older copies). |
| `bookings` | `0024` to `0035` (12 migrations, from `0024_loan_context`) | Loan and consumable-plan context, booking replacement, included hours, house bookings, organization link, three-decimal money, organization hours bank; one booking per submission and per cloned space (`0032`, `0033`), and a new price when a waiting booking moves (`0034`); defaults that let the previous release write during a rollback (`0035`). |
| `boxes` | `0013` to `0015` (3 migrations, from `0013_qrcode_external_source`) | External QR source; how a return scan was captured (`0014`); defaults that let the previous release write during a rollback (`0015`). |
| `card_designs` | `0004` to `0021` (18 migrations, from `0004_card_design_archived_at`) | Archived designs, Outfit font family, wallet credentials, event badge roles, staff cards, background eraser results, saved templates, eraser notice version and member opt-outs, later card and wallet fields, and wallet push tokens sealed at rest (`0020`; a stored value that is not a token is removed, and the device registers again); member-card revoke reasons as codes, with older free text moved to the staff note (`0021`). |
| `data_export` | `0002` to `0004` (3 migrations, from `0002_failure_code_pii_window`) | Failure code of an export; whether staff prepared it (`0003`); defaults that let the previous release write during a rollback (`0004`). |
| `devices` | `0006` to `0017` (12 migrations, from `0006_device_adapter_api`) | Device Adapter API: models, jobs, kiosk, media, artifacts and offline data; telemetry and detection tables; shelf checks (`0012`); database triggers that make adapter logs append-only (`0013`); repeated commands and shelf checks (`0015`), recording storage and media retry (`0016`), and a disabled NFC tag or PIN that can be assigned again (`0017`). |
| `encryption` | `0013_append_only_backfill` | The one change the encryption of old records may make to a record that otherwise cannot change: plain text to encrypted text. |
| `event_reimbursements` | `0009` to `0012` (4 migrations, from `0009_staff_claims`) | Staff claims; required stage ceiling; claim clock pause (`0011`) and the date an award claim is due (`0012`). |
| `events` | `0085` to `0116` (32 migrations, from `0085_loan_context`) | Loan context, event-booking decision and its guard, machine booking link, equipment, staff invite limits, crew and teams, series and check-in lists, search, external venue, card roles and badge prints, machine use linked to an event (`0100`, `0101`); one active registration per e-mail address (`0102`), help assignees (`0103`), pending series passes (`0104`), venue fee attempts (`0105`), check-in replay (`0106`), speaker check-in (`0107`, `0110`), stage activation failures (`0108`), paid places without a holder (`0109`), quoted currency (`0111`), published stage forms kept apart from drafts (`0112`), and prizes paid again or given back to a reinstated team (`0113`, `0114`); defaults that let the previous release write during a rollback (`0115`), with a trigger that fills the event of a certificate issued by the previous release; the one change the encryption of old records may make to feedback answers, certificate names and sent messages (`0116`). |
| `evidence` | `0010` to `0011` (2 migrations, from `0010_unusable_evidence_state`) | A state for a stored file that cannot be used; defaults that let the previous release write during a rollback (`0011`). |
| `forms_quiz` | `0001` to `0002` (2 migrations, from `0001_initial`) | New app: tests and their attempts. |
| `groupings` | `0001` to `0002` (2 migrations, from `0001_initial`) | New app: member and staff groupings, and who may use what. |
| `hardware_requests` | `0032` to `0035` (4 migrations, from `0032_return_quarantine`) | Returned items set aside for a check, one request per submission (`0033`), and the retry time of a return reminder (`0034`); defaults that let the previous release write during a rollback (`0035`). |
| `hosting_requests` | `0004` to `0005` (2 migrations, from `0004_requested_kind`) | Requested kind; a request wiped before this release also loses its space name, address and location (`0005`). |
| `id_programmes` | `0003_programme_archived_at` | Archived programmes. |
| `integrations` | `0052` to `0067` (16 migrations, from `0052_firebase_web_config`) | Firebase web config, platform credential switch, webhook secret, platform legal pages, authority email stream, money-notice timing, operator notice settings (wording and failure-alert timing), one email delivery per canonical identity; delivery lease token (`0061`), reminder routing and wording (`0062`), room delivery quota (`0063`), one WhatsApp template per category (`0064`), whether a notice was written for its reader or for staff (`0065`), and the imprint page (`0066`); defaults that let the previous release write during a rollback (`0067`). |
| `inventory` | `0018` to `0024` (7 migrations, from `0018_equipment_proposals`) | Kits and proposals, snapshot guards, consumable use receipts, event-only products, three-decimal money; declined restock drafts (`0023`) and rollback defaults (`0024`). |
| `machines` | `0034` to `0052` (19 migrations, from `0034_builtin_cnc_router_name`) | 0034 restores the built-in "CNC Router" name only where it was left as "Cnc Router"; 0036-0038 supervised sessions and membership machine scope; 0039-0040 machine access grants (0040 is a data step that converts certifications and is not undone by an image rollback); 0041-0042 consumable profiles and their seed from existing consumables (`0042` is a data step); 0043 per-type booking defaults, training notes and documents; safety tag-out (`0044`), one job per submission (`0045`), usage price (`0046`), required quiz (`0047`), consumables claimed by members (`0048`), declined restock drafts (`0049`), rollback defaults (`0050`), the same one change for old usage records (`0051`) and room for an encrypted usage note (`0052`). |
| `maintenance` | `0007` to `0017` (11 migrations, from `0007_issue_report_return_line`) | Repair issue from a return line, machine sessions, incident register, three-decimal money; cost currency (`0013`), document details (`0014`), reports about a machine by any active member (`0015`) and technician dispatch waiting states (`0016`); defaults that let the previous release write during a rollback (`0017`). |
| `makerspaces` | `0134` to `0180` (47 migrations, from `0134_loan_context_generations`) | Loan-context generations, guest passes, minors and volunteers, Fundraising role, member units, space kind, email sender verification, the global account profile (0152), the merge of per-space profiles (0153), storage quota reservations (0155), the Fundraising role (0156), guest-pass issuing intent (0157) and append-only guardian consent (0158); plan payment mode and renewal conditions (`0159`, `0160`), join order, holds and application files (`0161`, `0166`), card photo review and consent language (`0162`, `0172`), project showcase and teammate consent (`0163`, `0165`), membership pause and lost and found (`0164`), purge receipts (`0167`), renewal credit (`0168`, `0169`), older integration secrets sealed at rest (`0170`), storage reservation retry and proof (`0171`, `0175`), loan block for overdue items (`0173`), accessibility notes (`0174`), guest-pass invitations (`0176`), defaults that let the previous release write during a rollback (`0177`) and a vouch code for each open application (`0178`, non-atomic; it can run again after a stop); defaults that let the previous release write during a rollback (`0179`); erasure requests for guest-pass visitors who are not members (`0180`; after a rollback the previous release cannot open the erasure queue of a space that has such a request, and everything else works). |
| `managed_hosting` | `0002` to `0009` (8 migrations, from `0002_hosting_switch`) | Hosting switch, throttle rate, hosting type, platform default limits (`0006`), billing notice configuration (`0007`); open or closed hosting applications (`0008`) and invoice payment pages that are still open (`0009`). |
| `member_answers` | `0001_initial` | New app: answers of members to forms. |
| `notifications` | `0012` to `0018` (7 migrations, from `0012_browser_firebase_registration`) | Browser Firebase registrations, per-event choices (`0013`) and personal quiet hours (`0014`); the space notice board (`0015`) and its member units (`0016`); whether an inbox notice was written for its reader or for staff (`0017`); defaults that let the previous release write during a rollback (`0018`). |
| `operations` | `0018` to `0030` (13 migrations, from `0018_stock_ledger_append_only`) | Stock ledger rows cannot be changed or deleted; asset generation receipts, stock transfer retry key, report exports with their downloads and file cleanup (`0021` to `0025`), report day boundaries (`0026`), and whom a scheduled report reached (`0027`, `0028`); defaults that let the previous release write during a rollback (`0029`); how often a reminder could not be sent (`0030`: one new column with a fixed start value, no rows are rewritten, normally under a second). |
| `organizations` | `0009` to `0010` (2 migrations, from `0009_review_status`) | Review status; defaults that let the previous release write during a rollback (`0010`). |
| `payments` | `0046` to `0069` (24 migrations, from `0046_guest_pass_subject`) | Guest pass subject, donations, loan labels, three-decimal money, financial-year receipt series; dues per activation (`0052`), refund balances per capture (`0053`), one pledge per submission (`0054`), event money snapshots (`0055`), refund requests, reasons, dispatch and sent times (`0056`, `0058`, `0059`, `0064`), older refunds recovered (`0060`), replacement charges for programmes, bookings and entry fees (`0057`, `0061`, `0062`) and refunds the provider later reports as failed (`0063`), defaults that let the previous release write during a rollback (`0065`) and the check on cash refunds, which no longer counts a duplicate online payment that was already given back (`0066`), a refund case for a second paid event place that the update cancelled (`0067`), and the refund guard again, so that a late provider failure is recorded (`0068`) and a refund cannot move to another capture (`0069`). |
| `presence` | `0004` to `0010` (7 migrations, from `0004_display_screen`) | Display screens, account-level presence, display panel settings and Anthias players (`0006`); display set-up replay (`0007`) and privacy on staff screens (`0008`); defaults that let the previous release write during a rollback (`0009`, `0010`). |
| `procurement` | `0011` to `0014` (4 migrations, from `0011_money_three_decimals`) | Three-decimal money; cost currencies (`0012`) and receipt size (`0013`); defaults that let the previous release write during a rollback (`0014`). |
| `shop` | `0003` to `0010` (8 migrations, from `0003_shop_event_offer`) | Event offers, three-decimal money, order idempotency key, order request fingerprint (`0007`), stock movement delete guard (`0008`), one open cash drawer per space (`0009`), and uncollected orders whose reminder day had already passed get no late reminder (`0010`). |
| `space_controls` | `0002` to `0003` (2 migrations, from `0002_schedule_and_announcement_delivery`) | Schedules and platform announcements, each mailed at most once per person (`0003`). |
| `tenant_migration` | `0016` to `0024` (9 migrations, from `0016_reopened_handoff_history`) | Reopened moves, export and import attempts, archive records, people of an aborted import (`0020`), a pause for a one-space backup (`0021`), and an index on the keys of imported files (`0022`); defaults that let the previous release write during a rollback (`0023`); a sign of life from a running self-host export (`0024`). |

`machines/0017_seed_machine_type_metering_packs` was also edited so that a fresh database keeps the built-in names; databases that already applied it are corrected by `0034`.

Installations coming from 0.9.2 or 0.9.3 additionally apply every migration added in the 0.11.0 candidate (for example `hardware_requests` `0030` and `0031`).

If the server stops during the migrations (power, a full disk, a stopped container), fix the cause and run the update again. A migration is recorded as done only when it is complete, so the next run continues with the one that was interrupted. If the update itself fails after a migration ran, the site stays closed and the updater prints the command that goes on; the previous release never starts on a migrated database. See [update recovery](update-recovery.md). Five migrations are non-atomic and save their work step by step: `audit.0011`, `integrations.0042`, `makerspaces.0169`, `makerspaces.0178` and `notifications.0009`. Each keeps what is already done, and `audit.0011` replaces a half-built `audit_venue_fee_payment_idx` itself, so there is nothing to drop by hand. Several new migrations add database guards or data steps with no-op reverses, so they are not reversed by an application-image rollback.

`accounts.0077` (a walk-in with the same e-mail address as an account), `payments.0061` (a moved booking's replacement charge) and `devices.0017` (a disabled NFC tag or PIN assigned again) cannot be migrated backwards once one of them has been used: the older constraint refuses those rows and the rollback stops part way. Restore the pre-upgrade backup instead.

### Repair for earlier 1.0 source builds

Keep the standard pre-update backup. During forward PostgreSQL migration, Django checks databases that
already applied `makerspaces.0152`, `machines.0039` or `machines.0040`. It restores older account-profile
schema and tenant-scoped machine grant indexes in place before dependent migrations run. It also
reconciles earlier certification conversions where retained records prove the change, preserving later
staff decisions. `update.sh` prints a `SpaceWorks pre-1.0 repair:` summary for repairs that commit.

## New environment variables

None is required. All are optional and have working defaults; the full list with descriptions is in the [environment reference](environment-reference.md). New since the 0.11.0 candidate:

| Variable | Default | Purpose |
| --- | --- | --- |
| `HUB_LANDING_ENABLED` | on | The scrolling product page at `/`. |
| `THROTTLE_DEPLOYMENT_ANON` / `_USER` / `_DEVICE` | 600/min, 1200/min, 600/min | Deployment-wide rate ceilings. |
| `THROTTLE_PROFILE_LOOKUP`, `THROTTLE_PROFILE_LOOKUP_DAILY` | 30/min, 500/day | Signed-in profile reads. |
| `THROTTLE_HANDLE_CHECK`, `THROTTLE_HANDLE_CHECK_DAILY` | 20/min, 300/day | Username availability checks. |
| `THROTTLE_MINOR_PERSON_LOOKUP` | 60/min | Staff person lookup for minors and guardians. |
| `THROTTLE_ANTHIAS_PLAYER_CALL`, `THROTTLE_IMAGE_ADAPTER_TEST` | 20/min, 10/min | Anthias and image-adapter test calls. |
| `THROTTLE_DEVICE_ADAPTER`, `THROTTLE_DEVICE_ADAPTER_CREDENTIAL` | 300/min, 60/min | Signed adapter calls and credential checks. |
| `THROTTLE_ADAPTER_WATCH_START`, `THROTTLE_ADAPTER_WATCH_RELAY` | 10/min, 300/min | Camera watch. |
| `ANTHIAS_ALLOW_PRIVATE_HOSTS` | on (self-host), off (managed) | Anthias players on private addresses. |
| `GRAFANA_ALLOW_PRIVATE_HOSTS` | off | Grafana on a private address. |
| `OUTBOUND_BLOCKED_NETWORKS` | empty | Extra ranges tenant-configured outbound calls may never reach. |
| `ADAPTER_ACCESS_CACHE_TTL_SECONDS`, `ADAPTER_ARTIFACT_RETENTION_DAYS`, `ADAPTER_CACHE_KEY_*`, `ADAPTER_TELEMETRY_*`, `ADAPTER_TURN_*` | see reference | Device adapter caches, retention, telemetry rollups and TURN. |
| `CERTIFICATE_SHARED_RENDERER` | off | Event certificates on the shared card engine. |
| `ORGANIZATION_PUBLIC_DIRECTORY_ENABLED`, `ORGANIZATION_REVIEW_REQUIRED` | see reference | Organization directory and review. |
| `PUBLIC_SPACE_REQUESTS_ENABLED` | off | Public request form for a space or organization workspace on a self-hosted install. |
| `WEB_TELEMETRY_ALLOWED_ORIGINS` | empty | Origins a self-hosted page-analytics provider may use. |
| `WEB_TELEMETRY_MIXPANEL_TOKEN` | empty (off) | Public Mixpanel project token. See [app setup](web-telemetry-providers.md#mixpanel-product-setup) and the canonical [design-system rule 8.3](https://github.com/SpaceWorks-Labs/SpaceWorks-Design-System/blob/main/docs/product-rules.md). |
| `WEB_TELEMETRY_MIXPANEL_API_HOST` | `https://api.mixpanel.com` | Exact HTTPS collection origin; use `https://api-eu.mixpanel.com` for an EU project. |
| `WEB_TELEMETRY_MIXPANEL_SDK_HOST` | `https://cdn.mxpnl.com` | Exact HTTPS SDK origin with anonymous CORS (or a cross-origin mirror). Same-origin mirrors are refused. Used only with a token. |
| `SETUP_MFA_ENABLED` | unset (on) | First `setup_instance` run only: `y` or `n` for platform two-step sign-in. Later runs ignore it. |
| `SETUP_SOCIAL_PROVIDERS` | unset (all on) | First run only: comma list of `google,apple,github,clerk`, or `none`. Guided setup defaults to `google`. |
| `REDIS_IMAGE_TAG`, `REDIS_MAXMEMORY` | `7.4.11-alpine`, `512mb` | Bundled Redis (host settings in `.env`). |

Operators coming from 0.9.2 or 0.9.3 also have every variable added for the 0.11.0 candidate (see its upgrade guide).

## Upgrade steps in order

1. Back up the database and object storage and record the installed tag (see above).
2. Run the one-line installer and choose **1) Update to this release**. It stops services, starts the pinned Redis with its new empty volume, migrates and starts the application.
3. The updater runs `recompute_storage` and `claim_default_handles` once each (marker files in the install directory), and `erase_purged_card_details` on every update. On cloud, Helm and managed deployments run all three once after the migrate step.
4. If you run your own reverse proxy, let it pass request bodies of up to 10 MiB to the app (the app refuses larger ones, so larger exceptions can go; the `files.<domain>` storage host keeps its own), set `TRUSTED_PROXY_COUNT` to the number of proxies, and check the new rate limits against your integrations.
5. Review machine types, Anthias players and published printer queues as described above, then work through the checks below.

**If you created your own reporting objects in the analytics schemas.** The 1.0.0 money migrations change the type of money columns, which rewrites those tables. Before the first change they lock every view and materialized view that depends on an affected column, and refuse by name to continue if any of your materialized views holds data. Drop or empty those first (`REFRESH MATERIALIZED VIEW ... WITH NO DATA`), and recreate or refresh them after the update. Do not run `REFRESH MATERIALIZED VIEW` on your own views while the update is migrating: a refresh that waited behind the rewrite can see the rewritten table as empty, and store an empty result. SpaceWorks itself never refreshes materialized views.

## Verify before reopening

1. Check health/readiness, applied migrations (including a valid `audit_venue_fee_payment_idx`) and strict row-security status under the runtime login. Verify that the runtime role is neither superuser nor BYPASSRLS and owns no scoped tables.
2. Sign in as a member and staff actor with the configured second factor. Check the makerspace overview, separate Inventory and enabled module navigation.
3. Exercise an evidence upload and a complete authorized loan issue/return, with and without an event or booking context. Confirm stock and audit history. Check a staff booking with price confirmation and the areas used by the installation.
4. Inspect background workers or the selected free/brokerless scheduler, object storage and the configured local/provider email path. Check retained balances and offline receipts before enabling online payment credentials.
5. Check related facts, event linked finance and the loan-context reports with an authorized and an unauthorized staff actor.
6. Check a display screen and, if used, an Anthias player; the Redis container (`redis-cli ping` inside it) and that `redis_data` is mounted; one machine type's consumables. Check existing Shop orders, a QR revocation and its audit record, and any printed output used by the installation.

To return to the previous release, run `bash scripts/update.sh --rollback` or select **8) Roll back to the previous release and restore the pre-update database** in the installer. It verifies and restores the pre-update PostgreSQL backup and host configuration, then starts the previous image tags and records the result in `deployment.log` if the activity check passes. This restore is the only way back: the migrations are not undone one by one, and `makerspaces` `0180` refuses to be undone once a data erasure request names a guest or holds the time at which the person was told, so that neither is lost. If the check finds post-update activity, roll forward with a fixed release. If uploaded files also need recovery, use the matching object-storage backup. See [Rolling back](install-and-update.md#rolling-back) and [database recovery](update-recovery.md).

The upgrade rehearsal (`scripts/ci/install-rehearsal.sh`, run by hand) is written to install 0.9.3, inventory its schema, upgrade to the candidate build and check for new required columns on existing tables that lack database defaults. It then rolls back, compares the restored schema and seeded data with 0.9.3, and writes a record through the old backend image. Last, it upgrades again, revokes a staff grant and checks that rollback refuses while the upgraded release stays healthy.

Release status: **not released, and the release gates have not run.** Not run on the release commit: the full backend and
frontend test suites, the PostgreSQL scenarios, the Linux installer, the upgrade from 0.9.x with rollback, the browser
journeys and the checks of the published images. Do not read this procedure as a record that any of them has passed.
