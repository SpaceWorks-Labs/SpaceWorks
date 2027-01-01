#!/usr/bin/env bash
# Receive a space that moves to this server: show this server's key, then check and import the file.
# The file is made on the old server: Platform > Data & recovery > Self-host moves (decision 2294).
set +x
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
usage() {
  cat <<'USAGE'
usage: scripts/move-space.sh key
       scripts/move-space.sh import <file> --sha256 <code> [options]
       scripts/move-space.sh stop <number> [--confirm <name> --other-copy old-server|file]

  key      Show the key of this server. Paste it into the export on the old server.
  import   Check the file that was downloaded from the old server, and import the space.
  stop     Give up an import that cannot be finished, and delete the unfinished space it made.
           Without both answers it deletes nothing and names the space to confirm.

  --other-copy <where> For stop: the old server still has the space (old-server), or you have
                       a file of it that you can import (file). Otherwise this is the only copy.

  --sha256 <code>      The SHA-256 the old server shows beside the move (16 characters or more).
  --admin <username>   The platform superadmin of this server. Needed only when there are several.
  --slug <name>        Give the space another short name on this server.
  --decisions <file>   Say which person here belongs to an email address both servers know.
  --decisions-draft <new file>
                       Import nothing. Write that file, with one entry for each person, to fill in.
  --retry <number>     Finish an import that stopped. The number was printed when it started.
  --no-activate        Import the space but keep it closed.
USAGE
}
refuse() { printf '[SpaceWorks move] %s\n' "$*" >&2; exit 1; }
wrong_use() { printf '[SpaceWorks move] %s\n\n' "$*" >&2; usage >&2; exit 64; }

case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  key|import|stop) ;;
  *) wrong_use 'Say what to do: key, import or stop.' ;;
esac
source "$ROOT/scripts/install-owner.sh"
require_install_owner "$ROOT/scripts/move-space.sh" "$@"
action="$1"; shift
source "$ROOT/scripts/compose-deployment.sh"
check_file_only_names "$ROOT/.env" || exit $?

app() { bash "$ROOT/scripts/spaceworks-compose.sh" bundled run --rm --no-deps -T "$@"; }
# Prints MOVE-ADMIN=<number>, or MOVE-ADMINS=<usernames> when a name is needed.
find_admin() {
local found
found="$(app -e "MOVE_ADMIN=$admin" "$APP_SERVICE" --role management python manage.py shell -c '
import os
from apps.accounts.models import User
people = User.objects.filter(is_superuser=True, is_active=True, role=User.Role.SUPERADMIN).order_by("username")
name = os.environ["MOVE_ADMIN"]
chosen = list(people.filter(username=name) if name else people)
print(f"MOVE-ADMIN={chosen[0].pk}" if len(chosen) == 1 else "MOVE-ADMINS=" + ", ".join(p.username for p in people))
' < /dev/null)" || refuse 'The app did not answer. See whether it runs: bash scripts/spaceworks-compose.sh bundled ps'
actor="$(sed -n 's/^MOVE-ADMIN=\([0-9]\{1,\}\)[[:space:]]*$/\1/p' <<< "$found")"
[[ -n "$actor" ]] || refuse "Add --admin and one of these usernames: $(sed -n 's/^MOVE-ADMINS=//p' <<< "$found")"
}

if [[ "$action" == key ]]; then
  [[ $# == 0 ]] || wrong_use 'key takes nothing else.'
  key="$(deployment_value TENANT_MIGRATION_AGE_RECIPIENT)"
  [[ "$key" == age1* ]] || refuse 'This server has no restore key yet. Run: bash scripts/update.sh'
  echo '[SpaceWorks move] The key of this server. It is not secret; paste it into the export on the old server:' >&2
  printf '%s\n' "$key"
  exit 0
fi

if [[ "$action" == stop ]]; then
  number="${1:-}" confirm='' admin='' copy=''
  [[ "$number" =~ ^[0-9a-fA-F-]{32,36}$ ]] || wrong_use 'Name the import number to stop.'
  shift
  while (($#)); do
    [[ "$1" =~ ^--(confirm|admin|other-copy)$ && $# -ge 2 && -n "$2" && "$2" != -* ]] || wrong_use "Unknown option or missing value: $1"
    case "$1" in
      --confirm) confirm="$2" ;;
      --admin) admin="$2" ;;
      --other-copy) [[ "$2" == old-server || "$2" == file ]] || wrong_use '--other-copy is old-server or file.'; copy="$2" ;;
    esac
    shift 2
  done
  deployment_services
  find_admin
  app "$APP_SERVICE" --role management python manage.py stop_portable_import "$number" --actor-id "$actor" \
    ${confirm:+--confirm "$confirm"} ${copy:+--other-copy "$copy"} < /dev/null || refuse 'Not finished; the reason is above.'
  exit 0
fi

file='' code='' admin='' decisions='' draft='' options=()
while (($#)); do
  case "$1" in
    --sha256|--admin|--slug|--decisions|--decisions-draft|--retry)
      [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || wrong_use "$1 needs a value." ;;
  esac
  case "$1" in
    --sha256) code="${2,,}"; shift 2 ;;
    --admin) admin="$2"; shift 2 ;;
    --slug) options+=(--slug "$2"); shift 2 ;;
    --decisions) decisions="$2"; shift 2 ;;
    --decisions-draft) draft="$2"; shift 2 ;;
    --retry) options+=(--retry "$2"); shift 2 ;;
    --no-activate) options+=(--no-activate); shift ;;
    -*) wrong_use "Unknown option: $1" ;;
    *) [[ -z "$file" ]] || wrong_use 'Name one file.'; file="$1"; shift ;;
  esac
done
[[ -n "$file" ]] || wrong_use 'Name the file to import.'
[[ -f "$file" && -r "$file" ]] || refuse "There is no file $file that you can read."
[[ -z "$decisions" || ( -f "$decisions" && -r "$decisions" ) ]] || refuse "There is no file $decisions that you can read."
if [[ -n "$draft" ]]; then
  [[ -z "$decisions" && ${#options[@]} == 0 ]] || wrong_use '--decisions-draft imports nothing; leave out the other choices.'
  [[ ! -e "$draft" && ! -L "$draft" ]] || refuse "There is already a file $draft. Choose another name; nothing was changed."
fi
code="${code%…}"
[[ "$code" =~ ^[0-9a-f]{16,64}$ ]] \
  || refuse 'Add --sha256 and the code the old server shows beside the move: 16 characters or more, 0-9 and a-f.'
digest="$(sha256sum < "$file")"; digest="${digest%% *}"
[[ "$digest" == "$code"* ]] || refuse "The file is not the one the old server made. Its SHA-256 starts with ${digest:0:16}. Copy it again. Nothing was imported."
echo '[SpaceWorks move] The file is complete.'

deployment_services
find_admin

# The container's own user writes and removes the copies, so no owner or mode has to be set here.
work="/var/lib/spaceworks/ops/work/move-$(date -u +%Y%m%dT%H%M%SZ)-$$"
into_app() { app "$APP_SERVICE" --role management sh -c 'umask 077; set -C; cat > "$1"' sh "$1" < "$2"; }
trap 'app "$APP_SERVICE" --role management rm -f -- "$work.tar.age" "$work.json" < /dev/null >/dev/null 2>&1 || echo "[SpaceWorks move] Remove $work.* yourself." >&2' EXIT
into_app "$work.tar.age" "$file" || refuse 'The file could not be handed to the app. Is the disk full? Nothing was imported.'
if [[ -n "$decisions" ]]; then
  into_app "$work.json" "$decisions" || refuse 'The decisions file could not be handed to the app. Nothing was imported.'
  options+=(--decisions "$work.json")
fi
if [[ -n "$draft" ]]; then
  app "$APP_SERVICE" --role management python manage.py import_portable_tenant_dump \
    --archive "$work.tar.age" --sha256 "$digest" --actor-id "$actor" --decisions-draft "$work.json" < /dev/null >&2 \
    || refuse 'The list of people could not be written; the reason is above. Nothing was imported.'
  (set -C; app "$APP_SERVICE" --role management cat "$work.json" < /dev/null > "$draft") \
    || refuse "The list of people could not be saved as $draft. Remove that file if it is there, and try again. Nothing was imported."
  echo "[SpaceWorks move] Nothing was imported. Fill in every choice in $draft, then import with --decisions $draft"
  exit 0
fi
echo '[SpaceWorks move] Importing. A large space can take a long time; leave this window open.'
app "$APP_SERVICE" --role management python manage.py import_portable_tenant_dump \
  --archive "$work.tar.age" --sha256 "$digest" --actor-id "$actor" ${options[@]+"${options[@]}"} < /dev/null \
  || refuse 'The import did not finish; the reason is above. Keep the file. If it says to use --retry, wait 15 minutes, then run this command again and add --retry and the import number.'
echo "[SpaceWorks move] Done. Open the space and check it, then remove the file: rm $(printf '%q' "$file")"
