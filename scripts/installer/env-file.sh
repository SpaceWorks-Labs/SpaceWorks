#!/usr/bin/env bash
# The one reader and writer of the saved settings file. Values are read exactly as Docker Compose
# reads them, so a host script and a container never see two different values for one setting, and
# every rewrite is one atomic rename. The file is data: it is never sourced as shell code.
#
# Compose's rules (compose-go dotenv): inside '...' only \' is special; inside "..." the usual
# escapes work; an unquoted value ends at " #" and loses its trailing spaces; the last assignment
# of a repeated name wins. Compose replaces $NAME in unquoted and "..." values from its own
# environment, which a host script cannot reproduce, so such a value is refused with the remedy.

# Our scripts set these two for themselves and never export them, so an exported one comes from the operator's
# shell and must not redirect the settings. SPACEWORKS_STATIC_ENV_FILE is what one script passes to another.
[[ -z "${SETTINGS_FILE+x}" || "${SETTINGS_FILE@a}" != *x* ]] || unset SETTINGS_FILE
[[ -z "${STATIC_ENV+x}" || "${STATIC_ENV@a}" != *x* ]] || unset STATIC_ENV

env_file_refuse() {
  # Compose changes this value, so quotes around what is written there would give the app another one, even another key.
  if [[ "${3:-}" == changed ]]; then
    printf 'The saved setting %s %s The app does not use it as it is written. Write the value that the app uses now in single quotes: %s='\''value in use'\''\ndocs/update-recovery.md, "A setting that only the app has", shows how to do that without showing the value.\n' "$1" "$2" "$1" >&2
    return 65
  fi
  printf 'The saved setting %s %s Write it in single quotes: %s='\''value'\''\n' "$1" "$2" "$1" >&2
  return 65
}

# Print the value of one raw right-hand side. $1 is the name, for messages only.
env_value_decode() {
  local name="$1" raw="${2%$'\r'}" body rest out='' char next
  local single="^'(([^'\\\\]|\\\\.)*)'(.*)\$" double='^"(([^"\\]|\\.)*)"(.*)$' tail='^[[:space:]]*(#.*)?$'
  case "$raw" in
    \'*)
      [[ "$raw" =~ $single ]] || { env_file_refuse "$name" 'has no closing quote.'; return; }
      body="${BASH_REMATCH[1]}"; rest="${BASH_REMATCH[3]}"
      [[ "$rest" =~ $tail ]] || { env_file_refuse "$name" 'has text after its closing quote.'; return; }
      local escaped="\\'" quote="'"
      printf '%s' "${body//"$escaped"/"$quote"}" ;;
    \"*)
      [[ "$raw" =~ $double ]] || { env_file_refuse "$name" 'has no closing quote.'; return; }
      body="${BASH_REMATCH[1]}"; rest="${BASH_REMATCH[3]}"
      [[ "$rest" =~ $tail ]] || { env_file_refuse "$name" 'has text after its closing quote.'; return; }
      while [[ -n "$body" ]]; do
        char="${body:0:1}"; next="${body:1:1}"; body="${body:1}"
        if [[ "$char" == '$' ]]; then
          [[ "$next" == '$' ]] || { env_file_refuse "$name" 'contains a $ that Compose replaces.' changed; return; }
          body="${body:1}"
        elif [[ "$char" == \\ ]]; then
          body="${body:1}"
          case "$next" in
            n) char=$'\n' ;; r) char=$'\r' ;; t) char=$'\t' ;;
            \\|\"|'$') char="$next" ;;
            [abcfv0]) env_file_refuse "$name" 'uses an escape code.' changed; return ;;
            *) char="\\$next" ;;
          esac
        fi
        out+="$char"
      done
      printf '%s' "$out" ;;
    *)
      raw="${raw%%" #"*}"
      raw="${raw%"${raw##*[![:space:]]}"}"
      [[ "${raw//'$$'/}" != *'$'* ]] || { env_file_refuse "$name" 'contains a $ that Compose replaces.' changed; return; }
      printf '%s' "${raw//'$$'/'$'}" ;;
  esac
}

# Every raw right-hand side of KEY in FILE, one per line; an absent file has none.
env_file_raw() {
  [[ -e "$2" || -L "$2" ]] || return 0
  sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=[[:space:]]*//p" "$2"
}

env_file_value() {
  local lines
  lines="$(env_file_raw "$1" "$2")" || return
  env_value_decode "$1" "${lines##*$'\n'}"
}

# The names whose value differs between two settings files, never a value.
env_file_changed_names() {
  local name
  sed -n 's/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}\([A-Za-z_][A-Za-z0-9_]*\)[[:space:]]*=.*/\2/p' "$1" "$2" | LC_ALL=C sort -u \
    | while IFS= read -r name; do
      [[ "$(env_file_raw "$name" "$1")" == "$(env_file_raw "$name" "$2")" ]] || printf '%s\n' "$name"
    done
}

env_file_has() {
  grep -q "^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=" "$2"
}

# Set ENV_QUOTED to NAME=value, quoted so that Compose reads back exactly VALUE. Single quotes are
# literal but cannot hold a backslash before a quote or at the end; such a value is written bare, where
# a backslash is an ordinary character, or in double quotes with escapes. A value that does not read
# back as itself is refused here, before anything is written.
env_quote() {
  local name="$1" value="$2" form escaped='\' quote="'" bare='^[^[:space:]#][^[:space:]]*$'
  [[ "$value" != *$'\n'* && "$value" != *$'\r'* ]] || { echo "$name contains a forbidden line break." >&2; return 1; }
  ENV_QUOTED="$name='$value'"
  [[ "$value" == *[\'\\]* ]] || return 0
  local double="${value//"$escaped"/"$escaped$escaped"}"
  double="${double//\"/"$escaped"\"}"; double="${double//'$'/'$$'}"
  for form in "'${value//"$quote"/"$escaped$quote"}'" "${value//'$'/'$$'}" "\"$double\""; do
    [[ "$form" == [\'\"]* || "$form" =~ $bare ]] || continue
    ENV_QUOTED="$name=$form"
    # The dot keeps a trailing character that $(...) would drop.
    [[ "$(env_value_decode "$name" "$form" 2>/dev/null && printf .)" != "$value." ]] || return 0
  done
  echo "$name cannot be written so that it reads back unchanged; choose another value." >&2
  return 1
}

# Print KEY=value. Plain words stay bare; everything else is quoted by env_quote.
env_assignment() {
  local plain='^[A-Za-z0-9_./:@%+,=-]*$' ENV_QUOTED
  if [[ "$2" =~ $plain ]]; then printf '%s=%s\n' "$1" "$2"
  else env_quote "$1" "$2" || return; printf '%s\n' "$ENV_QUOTED"; fi
}

# env_file_update FILE KEY=VALUE... -KEY...  sets each KEY (in place, or appended) and removes each
# -KEY. The new file is complete, on disk and carries the old owner and mode before one rename
# puts it in place, so an interruption or a full disk always leaves the previous file whole.
env_file_update() {
  local file="$1" temporary entry key line text assignment='^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*='
  local -A lines=() named=()
  local order=()
  shift
  [[ -f "$file" && ! -L "$file" ]] || { echo 'The settings file must be a regular file; it was not changed.' >&2; return 1; }
  for entry; do
    case "$entry" in
      -*) named["${entry#-}"]=1 ;;
      *=*)
        key="${entry%%=*}"
        lines["$key"]="$(env_assignment "$key" "${entry#*=}")" || {
          echo 'The previous file is unchanged.' >&2; return 1
        }
        named["$key"]=1; order+=("$key") ;;
      *) return 64 ;;
    esac
  done
  temporary="$(umask 077; mktemp "$file.new.XXXXXX")" || return
  if ! (
    # Read it whole first: a read error must never look like the end of the file.
    text="$(cat -- "$file" && printf .)" || exit 1
    text="${text%.}"
    [[ -z "$text" || "$text" == *$'\n' ]] || text+=$'\n'
    while [[ -n "$text" ]]; do
      line="${text%%$'\n'*}"; text="${text#*$'\n'}"
      if [[ "$line" =~ $assignment && -n "${named[${BASH_REMATCH[2]}]:-}" ]]; then
        key="${BASH_REMATCH[2]}"
        [[ -n "${lines[$key]:-}" ]] || continue
        line="${lines[$key]}"; lines["$key"]=''
      fi
      printf '%s\n' "$line" || exit 1
    done
    for key in ${order[@]+"${order[@]}"}; do
      [[ -z "${lines[$key]}" ]] || printf '%s\n' "${lines[$key]}" || exit 1
      lines["$key"]=''
    done
  ) > "$temporary" || ! env_file_publish "$temporary" "$file"; then
    rm -f -- "$temporary"
    echo 'The settings file could not be rewritten. The previous file is unchanged.' >&2
    return 1
  fi
}

# Put FILE on the disk. An old sync that takes no file name flushes everything instead; where it does
# take one, a failure is a real one and must stop the rename.
env_file_flush() {
  if sync -- "${BASH_SOURCE[0]}" 2>/dev/null; then sync -- "$1"; else sync; fi
}

# Give TEMPORARY the owner and mode of FILE, flush it, then rename it over FILE.
env_file_publish() {
  local owner current
  owner="$(stat -c %u:%g -- "$2")" && current="$(stat -c %u:%g -- "$1")" || return
  [[ "$owner" == "$current" ]] || chown -- "$owner" "$1" || return
  chmod --reference="$2" -- "$1" || return
  env_file_flush "$1" || return
  mv -fT -- "$1" "$2"
}

# Append one quoted assignment: directly to the private file being built, else in one rename, so a power cut
# never leaves half a line. An existing setting is changed with env_file_update.
env_setting() {
  local file="${3:-${SETTINGS_FILE:-.env}}" ENV_QUOTED
  if [[ -z "${SETTINGS_FILE:-}" ]]; then
    env_settings_append "$file" "$1=$2" || die "$1 could not be saved in the settings file."
    return
  fi
  env_quote "$1" "$2" || die "$1 cannot be written to the settings file."
  [[ ! -s "$file" || -z "$(tail -c 1 "$file")" ]] || printf '\n' >> "$file" || die 'The settings file could not be written.'
  printf '%s\n' "$ENV_QUOTED" >> "$file" || die 'The settings file could not be written.'
  SETTINGS_LINES+=("$ENV_QUOTED")
}

# Append KEY=VALUE... to FILE in one rename: all of them, or the file stays as it was. The first settings
# file is private until it is complete, so there each one is simply added.
env_settings_append() {
  local file="$1" entry temporary ENV_QUOTED lines=()
  shift
  (($#)) || return 0
  for entry; do
    env_quote "${entry%%=*}" "${entry#*=}" || return
    lines+=("$ENV_QUOTED")
  done
  if [[ -n "${SETTINGS_FILE:-}" ]]; then
    for entry; do env_setting "${entry%%=*}" "${entry#*=}" "$file" || return; done
    return
  fi
  [[ -f "$file" && ! -L "$file" ]] || { echo 'The settings file must be a regular file; it was not changed.' >&2; return 1; }
  temporary="$(umask 077; mktemp "$file.new.XXXXXX")" || return
  if ! { cat -- "$file" && { [[ ! -s "$file" || -z "$(tail -c 1 "$file")" ]] || printf '\n'; } \
      && printf '%s\n' "${lines[@]}"; } > "$temporary" || ! env_file_publish "$temporary" "$file"; then
    rm -f -- "$temporary"
    echo 'The settings file could not be rewritten. The previous file is unchanged.' >&2
    return 1
  fi
}

# Our scripts end a temporary name with six random characters from mktemp, or 16 hexadecimal ones from
# root-files.py. A word ("backup", "Before") or a number ("251225") there was given by a person and stays.
has_random_end() {
  local end="${1##*.}"
  [[ "$end" =~ ^[0-9a-f]{16}$ ]] \
    || [[ "$end" =~ ^[[:alnum:]]{6}$ && ! "$end" =~ ^([[:alpha:]][[:lower:]]+|[[:upper:]]+|[0-9]+)$ ]]
}

# A run that was killed while it saved the settings leaves its private copy of them. Only the holder of
# the lock may write settings, so any such copy it finds in FOLDER is a leftover.
clear_settings_leftovers() {
  local copy mode folder="$1"
  for copy in "$folder"/.env.{new,building,control-plane}.?????? "$folder"/.env.new.???????????????? \
    "$folder/.env.before-services.new"; do
    [[ -f "$copy" && ! -L "$copy" ]] || continue
    [[ "$copy" == *.before-services.new ]] || has_random_end "$copy" || continue
    # Ours are private; Windows has no such mode.
    mode="$(stat -c %a -- "$copy" 2>/dev/null)" || continue
    [[ "$mode" == *0 || "$(uname -s)" != Linux ]] || continue
    rm -f -- "$copy" 2>/dev/null || true
  done
}

# Make the first settings file: run BUILDER, whose settings go to a private file beside it
# (SETTINGS_FILE), read that file back, then give it its name in one rename. A run that is refused or
# killed half-way therefore leaves no settings file, and the next run starts again from the answers.
build_settings_file() {
  local builder="$1" line at=0 SETTINGS_FILE STATIC_ENV SETTINGS_LINES=()
  [[ ! -e .env && ! -L .env ]] || die 'A settings file is already here; it was not replaced.'
  clear_settings_leftovers "$PWD"
  SETTINGS_FILE="$(umask 077; mktemp "$PWD/.env.building.XXXXXX")" || die 'The settings file could not be written.'
  STATIC_ENV="$SETTINGS_FILE"
  eval "set -- $(trap -p EXIT)"
  trap "rm -f -- $(printf %q "$SETTINGS_FILE"); ${3:-:}" EXIT
  case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*) python3 "$(dirname "${BASH_SOURCE[0]}")/private_files.py" secure "$SETTINGS_FILE" || die 'The settings file could not be made private.' ;;
  esac
  "$builder"
  while IFS= read -r line; do
    [[ "$line" != "${SETTINGS_LINES[at]:-}" ]] || at=$((at + 1))
  done < "$SETTINGS_FILE"
  ((at > 0 && at == ${#SETTINGS_LINES[@]})) || die 'The settings file is incomplete; check the free disk space and run setup again.'
  env_file_flush "$SETTINGS_FILE" && mv -T -- "$SETTINGS_FILE" .env || die 'The settings file could not be saved.'
  trap -- "${3:--}" EXIT
}

# Keep a dated private copy of the settings (KIND is before or applied); ENV_BACKUP names it. The caller has die.
backup_env() {
  local backup
  [[ ! -L "$ROOT/backups" ]] || die 'The backups directory must be local to this installation.'
  mkdir -p -m 700 -- "$ROOT/backups" || return
  backup="$(mktemp "$ROOT/backups/env-$1-$(date -u +%Y%m%dT%H%M%S.%NZ)-XXXXXX")" || return
  if ! cp -- "$ROOT/.env" "$backup"; then
    rm -f -- "$backup"
    return 1
  fi
  ENV_BACKUP="$backup"
}

# Keep the five newest copies.
prune_env_backups() (
  shopt -s nullglob
  cd "$ROOT/backups" || exit
  local file listing
  local -a copies=()
  for file in env-before-* env-applied-*; do
    # Include older script backups. Keep the current rollback copy and leave operator files alone.
    if [[ "$file" =~ ^env-(before|applied)-[0-9]{8}T[0-9]{6}(\.[0-9]{9})?Z-[[:alnum:]]+$ && "$file" != "${ENV_BACKUP##*/}" && -f "$file" && ! -L "$file" ]]; then
      copies+=("$file")
    fi
  done
  if (( ${#copies[@]} > 4 )); then
    listing="$(printf '%s\n' "${copies[@]}" | LC_ALL=C sort -t- -k3,3r -k4,4r | tail -n +5)" || exit
    mapfile -t copies <<< "$listing"
    rm -f -- "${copies[@]}"
  fi
)
