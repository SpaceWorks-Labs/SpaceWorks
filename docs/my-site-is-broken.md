# My site is broken

Start from what you see. Most problems are fixed by one of the first three checks. Nothing on this page deletes data.

> **Warning** Never run `docker compose down -v` or `docker volume prune`, even if a website tells you to. They delete
> the database and the uploaded files.

## Three checks first

Sign in to the server, go to the install folder and look at the services:

```bash
cd /opt/spaceworks
bash scripts/spaceworks-compose.sh bundled ps -a
df -h
```

| What you see | Go to |
| --- | --- |
| `Cannot connect to the Docker daemon` or `Docker is inaccessible` | [The page does not load](#the-page-does-not-load), step 1 |
| `backend`, `db` or `frontend` is missing, `Exited` or `Restarting` | [A service does not start](#a-service-does-not-start) |
| A disk at 95 per cent or more | [The disk is full, or services keep restarting](#the-disk-is-full-or-services-keep-restarting) |
| All `Up` | Pick what you see from the list below |

`orchestration-init`, `migrate` and `orchestration-ready` always say `Exited (0)`. They run once at each start. That is
normal; any other number in the brackets is not.

Pick what you see:

- The browser cannot reach the page at all: [The page does not load](#the-page-does-not-load)
- **502 Bad Gateway**: [Error 502](#error-502)
- **503** on every page, or one space answers **423**: [Error 503, or one space answers 423](#error-503-or-one-space-answers-423)
- The install or an update stopped with a message: [The install or update stopped](#the-install-or-update-stopped)
- The site works, but no email, code or reminder arrives: [No email, codes, reminders or backups](#no-email-codes-reminders-or-backups)
- Your password or code is refused: [You cannot sign in](#you-cannot-sign-in)

## The page does not load

1. **Is Docker running?** After a restart of the server it may not be. Start it, and make it start by itself:

   ```bash
   sudo systemctl enable --now docker
   bash scripts/spaceworks-compose.sh bundled up -d
   ```

   On Windows, Ubuntu (WSL2) must be running too: the steps for Windows are in [Quick install](hosting/quick-install.md).
2. **Does the server answer itself?**

   ```bash
   curl -sI http://localhost/ | head -n 1
   ```

   **You should see** a line that starts with `HTTP/1.1`. Then the site runs, and the problem is between you and the
   server: go to step 4. If your own web server sits in front, try `http://localhost:8080/`.
3. **Is another program using the port?** The start then stops with `port is already allocated` or
   `address already in use`. Find the program and stop it, then run `up -d` from step 1 again:

   ```bash
   sudo ss -ltnp '( sport = :80 or sport = :443 )'
   ```
4. **Does your web address point here?** The two answers must be the same address:

   ```bash
   getent hosts your-domain.example
   curl -s https://api.ipify.org; echo
   ```

   If they differ, correct the `A` record where you bought the domain. It can take an hour. Behind Cloudflare they always
   differ; check the tunnel or the record there instead. Also check that your provider's firewall lets ports 80 and 443 in.
5. **Does the browser warn about the certificate?** With automatic HTTPS, the reason is in this log. Most often the web
   address does not point here yet, or port 80 is closed:

   ```bash
   bash scripts/spaceworks-compose.sh bundled logs --tail 100 caddy
   ```

## Error 502

The website runs but cannot reach the app behind it. If the app was just restarted, wait a minute. Then:

```bash
bash scripts/spaceworks-compose.sh bundled ps backend
bash scripts/spaceworks-compose.sh bundled restart frontend
```

If `backend` is not `healthy`, restarting the website does not help: go to
[A service does not start](#a-service-does-not-start). If your own web server sits in front, reload it too.

## Error 503, or one space answers 423

SpaceWorks has closed itself to protect the data. Ask it why:

```bash
curl -s http://localhost/api/v1/
```

A `code` that starts with `deployment_` tells you the reason. `deployment_quarantined` means a restore has just finished:
follow [Sign in after a restore](runbooks/restore.md#sign-in-after-a-restore). For the other codes, and for one space that
answers 423, see [The recovery gate is closed](runbooks/recovery-gate.md).

No such code? Then the app or its database is starting or has stopped:

```bash
bash scripts/spaceworks-compose.sh bundled logs --tail 100 backend db
```

## A service does not start

Read the log of the service that is not `Up`. Put its name in place of `backend`:

```bash
bash scripts/spaceworks-compose.sh bundled logs --tail 100 backend
```

A line that starts with `SpaceWorks entrypoint refused startup:` says what is wrong. The service stops on purpose, with
code 78, before it can touch anything:

| The line says | Do this |
| --- | --- |
| `DATABASE_URL is missing`, or another setting is missing or not valid | Correct it in `.env`, then run `bash scripts/apply-settings.sh`. |
| `live database identity could not be verified` | The database is not reachable. Check that `db` is `Up` and read its log. |
| `live database identity disagrees with the host marker` | This is a different database from the one this server used last. Stop, and undo your last change to the database or `.env`. Do not delete the marker. |
| `launch capability was not granted` | The app was started by hand, without the start-up check. Start it with `bash scripts/spaceworks-compose.sh bundled up -d`. |

`bash scripts/spaceworks-compose.sh`, not plain `docker compose`, is the right command every time: it uses the settings
your install was made with.

If `migrate` shows a number other than 0, an update of the database stopped half-way. See
[A failed upgrade](runbooks/failed-upgrade.md).

## The install or update stopped

Read the last lines on the screen. The same text is in `/opt/spaceworks/install.log`. If it gives you a command to retry,
use exactly that command.

| The message | Do this |
| --- | --- |
| `The app did not become ready in time` | Read `bash scripts/spaceworks-compose.sh bundled logs --tail 100 backend`, fix the cause, then run `curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh \| sh -s -- --resume`. |
| `Another update owns ... (PID ...)` | Another update may still run. Put the number from the message in place of `1234`: `ps -p 1234`. If it lists a program, wait. Only if it lists nothing, run `bash scripts/update.sh --override-lock`. |
| `Another backup, restore, verification, or update is running.` | Wait until it ends, then try again. |
| `A release rollback is incomplete.` | Finish it first: `bash scripts/update.sh --rollback`. |
| `Could not validate an eligible published main release.` | The app must run before an update. Start it with `bash scripts/spaceworks-compose.sh bundled up -d`, then try again. |
| `rollback_post_update_activity` | Something was written after the update, so going back would delete it. The message names the tables. Stay on the new version and update again when a fixed release is out. |
| `rollback_unclassified_tables` | The database has tables the new version does not know, so it cannot guard a rollback. Stay on the new version and report the names in the message. |
| `rollback_backup_unverified` | The backup from before the update is missing or changed. The server stays on the new version. Do not copy another file in its place. |

Every other message of the installer is in [Install and update](install-and-update.md#troubleshooting). Did an update finish,
but the site is worse than before? See [A failed upgrade](runbooks/failed-upgrade.md).

## The disk is full, or services keep restarting

**The disk is full.** Uploads fail first, then the database stops. Free space safely with
[Storage is full](runbooks/storage-full.md).

**A service keeps restarting.** Ask whether it ran out of memory:

```bash
docker inspect --format '{{.State.OOMKilled}} {{.State.ExitCode}}' "$(bash scripts/spaceworks-compose.sh bundled ps -aq backend)"
```

`true`, or code `137`, means yes. Each service has its own limit, such as `SPACEWORKS_WEB_MEM_LIMIT` for the app and
`SPACEWORKS_WORKER_MEM_LIMIT` for the background work. Give the server more memory first, then raise the limit in `.env` and
run `bash scripts/apply-settings.sh`. The names and defaults are in
[Memory limits](environment-operations.md#memory-limits-for-containers).

## No email, codes, reminders or backups

The website works, but nothing arrives. The background services do this work:

```bash
bash scripts/spaceworks-compose.sh bundled ps worker beat redis
bash scripts/spaceworks-compose.sh bundled up -d --no-deps worker beat live
```

- **One of them is not `Up`:** the second command starts it. After a disaster restore they stay stopped until you do this.
  If you chose to run without Redis, there is no `worker` and no `redis`: leave them out.
- **All are `Up`:** open **Settings > Communication > Delivery log** in the console. It shows each message and why it
  failed. Then check [Email sending](how-to/email-sending.md).
- **They stop again:** see [Stuck jobs](runbooks/stuck-jobs.md).

## You cannot sign in

| What happens | Do this |
| --- | --- |
| You forgot your password | Press **Forgot password?** on the sign-in page. No email arrives? See the part above. |
| Your authenticator is lost | Use one of the recovery codes you saved. None left? Ask a Space Manager to reset your second step. |
| You are the only platform administrator | Follow [A superadmin is locked out](how-to/staff-and-superadmin-mfa.md#a-superadmin-is-locked-out). You need access to the server. |
| Too many wrong tries, or `ip_blocked` | Wait, or lift the block on the server: [Sign-in blocks and IP rules](how-to/staff-and-superadmin-mfa.md#sign-in-blocks-and-ip-rules). |
| Nobody can sign in, right after a restore | Follow [Sign in after a restore](runbooks/restore.md#sign-in-after-a-restore). |

## Still broken

Do not reinstall and do not delete anything. Save what the server says, so that somebody can help you:

```bash
cat .spaceworks-version
bash scripts/spaceworks-compose.sh bundled ps -a > ~/spaceworks-report.txt
bash scripts/spaceworks-compose.sh bundled logs --tail 300 backend worker beat db frontend >> ~/spaceworks-report.txt
```

Open `~/spaceworks-report.txt` and remove names, email addresses, passwords and keys. **Never share `.env`,
`age-identity.txt` or a backup file.** Then open an issue on the
[SpaceWorks GitHub page](https://github.com/SpaceWorks-Labs/SpaceWorks/issues) with the report, the version, what you did
last and what you see now. Did you find a security problem? Report it in private: see
[SECURITY](../.github/SECURITY.md).
