#!/usr/bin/env bash
# The one reader and writer of the saved settings file. Values are read exactly as Docker Compose
# reads them, so a host script and a container never see two different values for one setting, and
# every rewrite is one atomic rename. The file is data: it is never sourced as shell code.
#
# Compose's rules (compose-go dotenv): inside '...' only \' is special; inside "..." the usual
# escapes work; an unquoted value ends at " #" and loses its trailing spaces; the last assignment
# of a repeated name wins. Compose replaces $NAME in unquoted and "..." values from its own
# environment, which a host script cannot reproduce, so such a value is refused with the remedy.

env_file_refuse() {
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
          [[ "$next" == '$' ]] || { env_file_refuse "$name" 'contains a $ that Compose replaces.'; return; }
          body="${body:1}"
        elif [[ "$char" == \\ ]]; then
          body="${body:1}"
          case "$next" in
            n) char=$'\n' ;; r) char=$'\r' ;; t) char=$'\t' ;;
            \\|\"|'$') char="$next" ;;
            [abcfv0]) env_file_refuse "$name" 'uses an escape code.'; return ;;
            *) char="\\$next" ;;
          esac
        fi
        out+="$char"
      done
      printf '%s' "$out" ;;
    *)
      raw="${raw%%" #"*}"
      raw="${raw%"${raw##*[![:space:]]}"}"
      [[ "${raw//'$$'/}" != *'$'* ]] || { env_file_refuse "$name" 'contains a $ that Compose replaces.'; return; }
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

env_file_has() {
  grep -q "^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=" "$2"
}

env_value_writable() {
  [[ "$2" != *\\* ]] || {
    echo "$1 contains a backslash, which cannot be written safely to the settings file; choose a value without one." >&2
    return 1
  }
  [[ "$2" != *$'\n'* && "$2" != *$'\r'* ]] || { echo "$1 contains a forbidden line break." >&2; return 1; }
}

# Print KEY=value. Plain words stay bare; everything else is single-quoted, which Compose reads literally.
env_assignment() {
  local plain='^[A-Za-z0-9_./:@%+,=-]*$'
  env_value_writable "$1" "$2" || return
  if [[ "$2" =~ $plain ]]; then printf '%s=%s\n' "$1" "$2"
  else printf "%s='%s'\n" "$1" "${2//\'/\\\'}"; fi
}

# env_file_update FILE KEY=VALUE... -KEY...  sets each KEY (in place, or appended) and removes each
# -KEY. The new file is complete, on disk and carries the old owner and mode before one rename
# puts it in place, so an interruption or a full disk always leaves the previous file whole.
env_file_update() {
  local file="$1" temporary entry key line assignment='^[[:space:]]*(export[[:space:]]+)?([A-Za-z_][A-Za-z0-9_]*)[[:space:]]*='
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
    while IFS= read -r line || [[ -n "$line" ]]; do
      if [[ "$line" =~ $assignment && -n "${named[${BASH_REMATCH[2]}]:-}" ]]; then
        key="${BASH_REMATCH[2]}"
        [[ -n "${lines[$key]:-}" ]] || continue
        line="${lines[$key]}"; lines["$key"]=''
      fi
      printf '%s\n' "$line" || exit 1
    done < "$file"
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

# Give TEMPORARY the owner and mode of FILE, flush it, then rename it over FILE.
env_file_publish() {
  local owner current
  owner="$(stat -c %u:%g -- "$2")" && current="$(stat -c %u:%g -- "$1")" || return
  [[ "$owner" == "$current" ]] || chown -- "$owner" "$1" || return
  chmod --reference="$2" -- "$1" || return
  sync -- "$1" 2>/dev/null || sync || return
  mv -fT -- "$1" "$2"
}

# Append one quoted assignment to a file being built. An existing setting is changed with env_file_update.
env_setting() {
  local file="${3:-.env}"
  env_value_writable "$1" "$2" || die "$1 cannot be written to the settings file."
  [[ ! -s "$file" || -z "$(tail -c 1 "$file")" ]] || printf '\n' >> "$file" || return
  printf "%s='%s'\n" "$1" "${2//\'/\\\'}" >> "$file"
}
