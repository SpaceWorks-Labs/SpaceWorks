# Space Works — Development

Running Space Works from source for local development or contributing. If you just want to **run** Space Works,
use the [Quick start](../README.md#quickstart) instead — you don't need any of this.

## 1. Get the code

```bash
git clone https://github.com/SpaceWorks-Labs/SpaceWorks.git
cd SpaceWorks
```

## 2. Start everything

You need Docker and Bash. On Windows, use WSL2 or run the script from Git Bash with Docker Desktop.

The backend will not start without its encryption keys. On a new checkout, create the root `.env` once.
The script prints throwaway keys and needs Python 3 with the `cryptography` package. Install that first:

- Ubuntu, Debian and WSL2: `sudo apt install python3-cryptography`.
- Fedora: `sudo dnf install python3-cryptography`. Arch: `sudo pacman -S python-cryptography`.
- Windows, in Git Bash: `python -m pip install cryptography`.
- macOS and any other Linux: use a virtual environment, because the system's Python may refuse a plain `pip install`.
  Run `python3 -m venv ~/.spaceworks-keys`, then `source ~/.spaceworks-keys/bin/activate` and
  `pip install cryptography`.

Do not run the next command over an `.env` you already have.

```bash
python3 scripts/ci/throwaway_keys.py > .env
```

In Git Bash on Windows the command is `python`, not `python3`.

Keep that file: data written with these keys cannot be read without them. Then:

```bash
./scripts/dev.sh up --build
./scripts/dev.sh run --rm --no-deps backend --role management python manage.py seed_demo   # first run only
```

This runs the database, Redis, storage, Django, the workers and Vite, and reloads when you edit. Python and Node
packages stay inside the containers. Every other setting has a default that suits local work; `.env.example`
lists them for a real installation.

- Public site: `http://localhost:5000`. The demo space is at `/m/makerspace`.
- API reference: `http://localhost:8000/docs/`. The schema is at `/schema/`.

More about this stack, worktrees and known traps: [docs/DEV-WORKFLOW.md](../docs/DEV-WORKFLOW.md).

## Run the parts directly (Linux and macOS only)

Use this only when you cannot run the whole stack in Docker. The backend does not start on Windows this way,
because `apps/backup` needs `fcntl`. You need Python 3.12 or newer, and Node 20.19+ or 22.12+.
On Ubuntu and Debian, also run `sudo apt install python3-venv`: without it `python3 -m venv` stops.

```bash
docker compose up -d db minio createbuckets
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env` with these names. Do not copy `.env.example` first: its empty key lines would win over
lines added later.

```env
SECRET_KEY=
API_CLIENT_ENC_KEY=
AUDIT_MAC_MASTER_KEY=
PII_MASTER_KEY=
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
DATABASE_URL=postgres://makerspace:makerspace@localhost:5432/makerspace_manager
CORS_ALLOWED_ORIGINS=http://localhost:5000,http://localhost:5173
PLATFORM_STAFF_ORIGINS=http://localhost:5000,http://localhost:5173
AWS_ACCESS_KEY_ID=minioadmin
AWS_SECRET_ACCESS_KEY=minioadmin
```

`PLATFORM_STAFF_ORIGINS` names the addresses where the `superadmin` account may sign in. The two `AWS_` values are the
local MinIO's own; without them every upload fails.

With the environment active, `python ../scripts/ci/throwaway_keys.py` prints a value for each of the four keys. Paste them in, keep the
file private and never use these keys outside your own machine. Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver      # http://localhost:8000
```

In a second terminal:

```bash
cd frontend
cp .env.example .env            # VITE_API_URL=http://localhost:8000/api
npm install
npm run dev                     # http://localhost:5000
```

> The frontend Docker image builds on `node:22-alpine` (npm 10). If you regenerate
> `frontend/package-lock.json` on a newer Node/npm, do it inside that image so the lockfile stays
> in sync with the build, otherwise the Docker `npm ci` fails:
> `docker run --rm -v "$PWD/frontend:/app" -w /app node:22-alpine npm install --package-lock-only`

## Tests

Run tests locally before pushing:

```bash
./scripts/dev.sh test
./scripts/dev.sh e2e
```

The release workflow builds/publishes backend/frontend images, creates the GitHub Release, promotes
rolling tags and optionally deploys through the self-hosted runner. The Tests workflow runs the
backend and frontend suites on pull requests into `main` or `dev` and on pushes to `dev`.
Playwright runs locally. The Security Audit workflow audits backend and frontend dependencies
when their lockfiles change and weekly.

## Releases (maintainers)

Every commit pushed to `main` triggers `.github/workflows/release.yml`. It builds and publishes both
Docker images, then creates a tagged GitHub Release with generated notes. The release title shows the
version from `VERSION` (for example, `SpaceWorks 0.5.1`), while its internal tag remains immutable, such as
`v0.5.1-main.42.a1b2c3d4e5f6`, so host updates always select one exact build.

After both images succeed, the current `main` build is promoted to the rolling `:X.Y`, `:main`, and
`:latest` tags. The workflow then removes older Releases and GHCR versions while retaining the current
and immediately previous builds for automatic application rollback. If a newer commit reaches `main`
while an older build is running, the older build cannot promote or clean up the newer release.

The root **`VERSION`** file selects the release series. Bump it to a semantic version such as `1.0.0`
when starting a new series; ordinary commits should leave it unchanged.

> One-time org setup: the `spaceworks-backend` and `spaceworks-frontend` GHCR packages must be set to **Public**
> (org → Packages → each package → visibility) so anyone can `docker compose pull` without logging in.
