#!/usr/bin/env bash
# Shared scanner policy for the audited full-host event/finance intake path.
# 3 GiB for the scanner and 2 GiB for the rest of SpaceWorks, which is not running yet at this point.
SCANNER_FREE_MEMORY_KB=$((5 * 1024 * 1024))

# Memory a new program can use now, in KiB; empty when this host does not say.
setup_available_memory_kb() {
  awk '/^MemAvailable:/ {print $2}' "${SETUP_MEMINFO_FILE:-/proc/meminfo}" 2>/dev/null || true
}

quick_setup_scanner() {
  local available found
  available="$(setup_available_memory_kb)"
  if [[ "$available" =~ ^[0-9]+$ ]] && ((available >= SCANNER_FREE_MEMORY_KB)); then
    SETUP_SCAN_MODE=bundled
    echo 'File scanning: on. The bundled ClamAV virus scanner needs at least 3 GiB of RAM in addition to the app stack.'
    return
  fi
  found='its free memory could not be read'
  [[ ! "$available" =~ ^[0-9]+$ ]] || found="it has $((available / 1024)) MiB free"
  echo "File scanning: the virus scanner was left off. This server needs $((SCANNER_FREE_MEMORY_KB / 1024)) MiB of free memory for it and SpaceWorks together, and $found."
  echo '  Uploaded files are not scanned until you turn it on. After adding memory, follow "Turn on the virus scanner later" in'
  echo '  https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/hosting/quick-install.md#turn-on-the-virus-scanner-later'
}

ask_setup_scanner() {
  SETUP_SCAN_MODE=none; SETUP_CLAMD_HOST=''; SETUP_CLAMD_PORT=3310
  if [[ ",${SETUP_SELECTED_AREAS}," == *,events,* && "$HTTPS_MODE" != 1 ]]; then
    if [[ "${SETUP_QUICK:-N}" == Y ]]; then quick_setup_scanner; return 0; fi
    echo 'File scanning: bundled ClamAV needs at least 3 GiB of RAM for the scanner. External requires a private scanner or protected tunnel.'
    question SETUP_SCAN_MODE 'File scanning (bundled/external/none)' bundled choices:bundled,external,none || return
    if [[ "$SETUP_SCAN_MODE" == external ]]; then
      question SETUP_CLAMD_HOST 'Private scanner host' '' host || return
      question SETUP_CLAMD_PORT 'Private scanner port' 3310 integer:1:65535 || return
    fi
  fi
  if [[ "$SETUP_SCAN_MODE" == none ]]; then
    echo 'Malware scanning is disabled. Uploaded files remain unscanned; change this policy before accepting untrusted files if scanning is required.'
  fi
}

write_setup_scanner_environment() {
  local mode="${SETUP_SCAN_MODE:-none}"
  case "$mode" in
    bundled)
      env_setting UPLOAD_SCAN_POLICY clamav
      env_setting CLAMD_HOST clamav
      env_setting CLAMD_PORT 3310
      env_setting COMPOSE_PROFILES clamav
      ;;
    external)
      [[ -n "${SETUP_CLAMD_HOST:-}" ]] || return 64
      env_setting UPLOAD_SCAN_POLICY clamav
      env_setting CLAMD_HOST "$SETUP_CLAMD_HOST"
      env_setting CLAMD_PORT "${SETUP_CLAMD_PORT:-3310}"
      ;;
    none) env_setting UPLOAD_SCAN_POLICY none ;;
    *) return 64 ;;
  esac
}
