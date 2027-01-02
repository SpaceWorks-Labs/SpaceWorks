---
title: Free hosting behind Cloudflare
group: Hosting
order: 65
summary: Run the bundled stack on an always-free VM or a home server with no open ports, through a Cloudflare Tunnel, with Cloudflare R2 for files and Resend for email - and why Workers alone cannot host it.
---

# Free hosting behind Cloudflare

The full stack (the app, the worker and scheduler, PostgreSQL and Redis) needs a machine that stays on. The free
route is therefore **one always-free virtual machine, or a computer at home, with Cloudflare in front of it**:

| Piece | Where | Why |
| --- | --- | --- |
| The stack | An always-free VM, or a home server | Long-running processes, PostgreSQL, Redis and background jobs. |
| HTTPS, DNS, caching, basic WAF | Cloudflare (free plan) | Ends the visitor's HTTPS and shields your server. |
| Cloudflare Tunnel | A `cloudflared` container the installer adds | It dials **out** to Cloudflare, so the server needs **no open inbound port** and no public IP. |
| File storage | Cloudflare R2 | Files live outside the machine and survive its loss. |
| Email | Resend (free tier) | A verified sending domain is required for reminders and sign-in links. |

Free tiers and always-free VM rules change, and a VM that sits idle can be reclaimed. Check each provider's
current limits. This route was checked against configuration and the installer's own tests, **not** against a live
Cloudflare account, so run through it once before you rely on it.

## What the installer sets up

Choosing **4) Cloudflare Tunnel** at the HTTPS question writes `SPACEWORKS_TUNNEL=cloudflare` and
`CLOUDFLARE_TUNNEL_TOKEN` into the owner-only `.env` and adds the overlay `docker/compose.cloudflared.yml`
on top of the Caddy layer:

- Caddy keeps all the routing (member share cards, the block of internal routes, the website and the API) but
  listens for **plain HTTP on the private Compose network only**: no host port is published at all.
- A pinned `cloudflare/cloudflared` container dials out and forwards your host name to `http://caddy:80`. It
  starts after Caddy, restarts on failure and has a health check.
- **`/control/` is never reachable through the tunnel.** The installer refuses `CONTROL_PLANE_PROXY=true` and the
  SSH-tunnel port in this mode, and Compose selection fails if they are set later. Reach the control panel from
  the server itself (see [Self-hosting](../self-hosting.md)).
- File storage must be outside (R2). Bundled storage would need a second public host name and certificate.

## 1. Get a machine

**An always-free VM (for example Oracle Cloud Always Free, Arm).** Create an Ubuntu LTS instance with as much of the
free CPU and memory as the allowance gives you (the stack needs 2 GB at the floor, 4 GB recommended; see the
requirements in [Choose a hosting method](index.md#requirements)), and your SSH key. Release images support
`aarch64`. **Open nothing except SSH**: leave the cloud firewall's inbound rules alone.

**A computer at home.** Any always-on 64-bit Linux machine. Nothing is forwarded on your router, and a changing
home IP address does not matter because the tunnel dials out.

## 2. Put your domain on Cloudflare

Add your domain to a free Cloudflare account and switch the registrar's nameservers to Cloudflare's. Pick a host
name for the site, for example `members.example.org`.

## 3. Create the tunnel

1. In the Cloudflare dashboard open **Zero Trust** (choose the free plan), then **Networks, Tunnels, Create a
   tunnel, Cloudflared**.
2. Name it. On the install page choose the **Docker** connector and **copy only the token**, the long string after
   `--token`. Do not run the command it shows; the installer starts the connector. Treat the token as a password:
   whoever holds it can run your tunnel.
3. Add a **public hostname**:
   - **Hostname:** `members.example.org`
   - **Service type:** `HTTP`
   - **URL:** `caddy:80`

   `caddy` is the edge container's name on the stack's private network, where the connector runs. Cloudflare
   creates the proxied DNS record (a `CNAME` to the tunnel) for you.

## 4. Create the R2 buckets

R2 is S3-compatible. Create **two buckets** (names are examples): `sw-private` for evidence and documents and
`sw-public` for catalogue images.

1. **R2, Create bucket** for each. Keep `sw-private` private.
2. **Public bucket:** give `sw-public` a **custom domain** such as `img.example.org` (R2, the bucket, Settings,
   Custom domains). Its address is your *public image base URL*. The public bucket holds nothing private.
3. **API token:** **R2, Manage API tokens, Create** with **Object Read and Write**, limited to those two buckets.
   Note the **Access Key ID**, **Secret Access Key** and the account endpoint
   `https://<account-id>.r2.cloudflarestorage.com`. The secret is shown once.
4. **CORS on the private bucket.** The browser uploads evidence straight to R2, so `sw-private` needs a rule for your
   site's origin (R2, the bucket, Settings, CORS policy):

   ```json
   [
     {
       "AllowedOrigins": ["https://members.example.org"],
       "AllowedMethods": ["GET", "HEAD", "PUT", "POST"],
       "AllowedHeaders": ["*"],
       "ExposeHeaders": ["ETag"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```

   The origin must match your site address exactly, with `https://` and no path or trailing slash.

R2 stores objects without version history or object lock, so the installer uses the **limited** storage profile
(presigned `PUT`; the upload size is checked after the upload). Evidence rows, scans and the audit log stay in the
database either way. Both the backend endpoint and the browser-facing endpoint are the account endpoint above, and
the browser-facing address must be a public HTTPS address (see
[Hybrid setups](hybrid.md#file-storage) and the browser-facing rules in
[Mix and match](../deploy/mix-and-match.md)).

## 5. Set up email with Resend

1. In Resend, **Domains, Add domain** for the domain you send from and add the DNS records it shows (SPF and
   DKIM) in Cloudflare DNS. Set each to **DNS only** (grey cloud), then wait until Resend shows the domain as
   verified.
2. Create an API key limited to sending.
3. Either:
   - answer **Email: 2) Use an SMTP server now** in the installer with host `smtp.resend.com`, port `587`,
     STARTTLS on, user `resend`, the API key as the password and a sender on your verified domain; or
   - choose **Email: 1) later** and, after install, open **Platform settings > Email** in the staff console, pick **Resend** and
     paste the API key.
4. Send a test message before inviting people. Check Resend's current free sending limits.

## 6. Install

On the machine:

```sh
curl -fsSL https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh | sh
```

Answer the questions. The ones that matter here:

| Question | Answer |
| --- | --- |
| HTTPS | `4) Cloudflare Tunnel` |
| Public API/server domain | `members.example.org` |
| Cloudflare Tunnel token | the token from step 3 (typed hidden; stored only in the owner-only `.env`) |
| File storage | `2) An outside S3-compatible service`, your R2 endpoint, region `auto`, the two buckets, the key pair and the public image base URL |
| Email | as in step 5 |

For an unattended install put these in the answers file (keep it mode `0600`):

```json
{"schema_version": 1, "confirmed": true, "answers": {
  "ORG_NAME": "My Organization", "MSNAME": "My Makerspace",
  "ADMINEMAIL": "owner@example.org",
  "HTTPS_MODE": "4", "PUBLIC_DOMAIN": "members.example.org",
  "CLOUDFLARE_TUNNEL_TOKEN": "<token>",
  "STORAGE": "2", "S3_ENDPOINT": "https://<account-id>.r2.cloudflarestorage.com", "S3_REGION": "auto",
  "PRIVATE_BUCKET": "sw-private", "IMAGE_BUCKET": "sw-public", "S3_ACCESS_KEY": "<key id>",
  "S3_SECRET_KEY": "<secret>", "IMAGE_BASE_URL": "https://img.example.org"}}
```

Check the connector with `bash scripts/spaceworks-compose.sh bundled ps`: `cloudflared` should be healthy, and the
tunnel shows **Healthy** in the dashboard. Then open `https://members.example.org/admin` and sign in.

To switch an existing install, set these in `.env` (never quote-expand them in a shell), remove any
`CONTROL_PLANE_PROXY=true` and `CONTROL_PLANE_TUNNEL_PORT`, and run `bash scripts/spaceworks-compose.sh bundled up -d`:

```sh
SPACEWORKS_TUNNEL='cloudflare'
CLOUDFLARE_TUNNEL_TOKEN='<token>'
```

The layer must already be the automatic-HTTPS one (`.spaceworks-layer` says `tls`). Rerunning the installer on an
existing install updates it and keeps these settings.

## 7. HTTPS and the visitor's address

- The browser's HTTPS ends at Cloudflare; the hop to your machine travels inside the tunnel's own encrypted
  connection. There is no origin certificate to manage. Turn on **Always Use HTTPS** in Cloudflare.
- Rate limits and lockouts are per visitor. The installer sets `TRUSTED_PROXY_COUNT=2` (visitor, then the
  connector) and the overlay lets Caddy read Cloudflare's `Cf-Connecting-Ip`. This is safe only because the tunnel
  is the **only** way in: no port is published, so nobody can send that header from outside Cloudflare. Never also
  expose a port.

## 8. Cloudflare settings on the free plan

- **Do not cache dynamic pages.** Cache only static files; bypass the cache for `/api`, `/admin`, `/member` and
  anything that carries a session. Turn off Rocket Loader and any HTML-rewriting setting.
- **Webhooks.** Do not challenge provider calls to `/api/` webhook paths (payment, email providers); add a skip rule
  if Bot Fight Mode blocks them.
- The block of internal routes (`/api/v1/internal`, `/api/v1/metrics`) is done by Caddy before anything reaches the
  app; a Cloudflare WAF rule that blocks the same paths is an optional second layer.

## 9. Backups

A free VM can be reclaimed or lost, so back up off the machine. In **Backup and restore, Offsite copies** add a
**second R2 bucket** (separate token, never the app's file buckets) as an offsite destination; see
[Backups and restore](backups.md). Keep the encryption key somewhere other than the machine. A restore onto a new
machine reuses the same tunnel token, or a new tunnel with a new token in `.env`.

## Why Workers alone cannot host this

Cloudflare Workers and Pages cannot run the platform by themselves:

- **CPU limits.** Workers allow only a small amount of CPU time per request on the free plan; PDF, image and
  report work, and the Django request path, exceed it.
- **Native libraries.** Image handling and other dependencies use native libraries that do not run in the Workers
  runtime.
- **Data services.** The app needs PostgreSQL 16 or 17 and, for the full layout, Redis. Workers cannot run them, and a
  hosted database does not remove the other limits.
- **Long-running processes.** The Celery worker, scheduler and live-event streams are long-running; Workers are
  request-driven and short-lived.

Hence a VM plus Tunnel. Workers can still help at the edges, for example a cron trigger for the free profile or a
static website on Cloudflare Pages (see [Cloud and providers](cloud.md)), but not as the only compute.

## Troubleshooting

- **502 or Bad gateway.** The tunnel is up but cannot reach the edge. Check the public hostname is `HTTP` with URL
  `caddy:80`, and run `bash scripts/spaceworks-compose.sh bundled ps`.
- **Tunnel shows Down.** `bash scripts/spaceworks-compose.sh bundled logs cloudflared`. The machine needs outbound
  access to Cloudflare. A wrong or rotated token fails to connect: fix `CLOUDFLARE_TUNNEL_TOKEN` in `.env` and run
  `up -d`.
- **Uploads fail in the browser.** The private bucket's CORS origin does not exactly match your site address, or
  the browser-facing storage endpoint is not a public HTTPS address.
- **Many people hit one rate limit.** The app is not seeing the visitor's address; confirm traffic reaches it only
  through the tunnel.
