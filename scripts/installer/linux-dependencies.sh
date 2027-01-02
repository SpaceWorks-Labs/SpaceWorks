#!/usr/bin/env bash
# System packages: named before anything changes, installed only after a yes (decision 2012).

# Set PACKAGES to the missing base tools, plus Python when the optional runner needs it.
base_dependency_packages() {
  local name
  PACKAGES=()
  for name in ${missing[@]+"${missing[@]}"}; do
    case "$name" in curl|tar|util-linux) PACKAGES+=("$name") ;; esac
  done
  if [[ "${INSTALL_RUNNER:-N}" =~ ^[Yy] ]] && ! command -v python3 >/dev/null 2>&1; then PACKAGES+=(python3); fi
}

# One readable line with every package this host would get.
linux_dependency_packages() {
  local PACKAGES names=()
  base_dependency_packages
  names=(${PACKAGES[@]+"${PACKAGES[@]}"})
  case "$PACKAGE_FAMILY:$MISSING_DOCKER:$MISSING_COMPOSE" in
    apt:1:*) names+=(docker.io docker-compose-v2) ;;
    dnf:1:*) names+=(docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin) ;;
    pacman:1:*|zypper:1:*) names+=(docker docker-compose) ;;
    apt:0:1) names+=(docker-compose-v2) ;;
    dnf:0:1) names+=(docker-compose-plugin) ;;
    pacman:0:1|zypper:0:1) names+=(docker-compose) ;;
  esac
  ((${#names[@]})) || names=('no system packages')
  printf '%s' "${names[*]}"
}

# A fresh install showed this list in the plan its operator confirmed. An update or a resume did not.
confirm_linux_dependencies() {
  local reply list
  [[ "$ACTION" != fresh || "${ANSWERS_CONFIRMED:-}" != yes ]] || return 0
  [[ "${INSTALL_ASSUME_YES:-0}" != 1 ]] || return 0
  list="$(linux_dependency_packages)"
  [[ "${SETUP_NON_INTERACTIVE:-0}" != 1 ]] \
    || die "This server needs these system packages: $list. Install them yourself, or rerun with --yes to let the installer do it. Nothing was changed."
  reply="$(prompt "This server needs these system packages: $list. Install them now? [y/N]: ")" || die 'No answer was given. Nothing was changed.'
  [[ "$reply" =~ ^[Yy]([Ee][Ss])?$ ]] || die "Nothing was changed. Install these packages, then rerun: $list."
}

install_linux_dependencies() {
  local PACKAGES manager repo_os
  base_dependency_packages
  case "$PACKAGE_FAMILY" in
    apt)
      ${SUDO[@]+"${SUDO[@]}"} apt-get update
      ((${#PACKAGES[@]} == 0)) \
        || ${SUDO[@]+"${SUDO[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get install -y "${PACKAGES[@]}"
      [[ "$MISSING_DOCKER" == 0 ]] \
        || ${SUDO[@]+"${SUDO[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io
      if [[ "$MISSING_COMPOSE" == 1 ]]; then
        ${SUDO[@]+"${SUDO[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get install -y docker-compose-v2 \
          || ${SUDO[@]+"${SUDO[@]}"} env DEBIAN_FRONTEND=noninteractive apt-get install -y docker-compose-plugin \
          || true
      fi
      ;;
    dnf)
      manager=dnf; command -v dnf >/dev/null 2>&1 || manager=yum
      ((${#PACKAGES[@]} == 0)) || ${SUDO[@]+"${SUDO[@]}"} "$manager" install -y "${PACKAGES[@]}"
      if [[ "$MISSING_DOCKER" == 1 ]]; then
        repo_os=centos
        [[ "${ID:-}" == fedora ]] && repo_os=fedora
        [[ "${ID:-}" == rhel ]] && repo_os=rhel
        if [[ "$manager" == dnf ]]; then
          ${SUDO[@]+"${SUDO[@]}"} dnf install -y dnf-plugins-core
          ${SUDO[@]+"${SUDO[@]}"} dnf config-manager --add-repo "https://download.docker.com/linux/$repo_os/docker-ce.repo" \
            || ${SUDO[@]+"${SUDO[@]}"} dnf config-manager addrepo --from-repofile="https://download.docker.com/linux/$repo_os/docker-ce.repo"
        else
          ${SUDO[@]+"${SUDO[@]}"} yum install -y yum-utils
          ${SUDO[@]+"${SUDO[@]}"} yum-config-manager --add-repo "https://download.docker.com/linux/$repo_os/docker-ce.repo"
        fi
        ${SUDO[@]+"${SUDO[@]}"} "$manager" install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
      elif [[ "$MISSING_COMPOSE" == 1 ]]; then
        ${SUDO[@]+"${SUDO[@]}"} "$manager" install -y docker-compose-plugin || true
      fi
      ;;
    pacman)
      # Never -Syu: that upgrades the whole server, kernel included. -S uses the package lists it already has.
      if [[ "$MISSING_DOCKER" == 1 ]]; then PACKAGES+=(docker); fi
      if [[ "$MISSING_COMPOSE" == 1 ]]; then PACKAGES+=(docker-compose); fi
      ((${#PACKAGES[@]} == 0)) || ${SUDO[@]+"${SUDO[@]}"} pacman -S --needed --noconfirm "${PACKAGES[@]}" \
        || die 'pacman could not install the packages; its package lists may be old. Upgrade this server yourself (pacman -Syu), then rerun.'
      ;;
    zypper)
      if [[ "$MISSING_DOCKER" == 1 ]]; then PACKAGES+=(docker); fi
      if [[ "$MISSING_COMPOSE" == 1 ]]; then PACKAGES+=(docker-compose); fi
      ((${#PACKAGES[@]} == 0)) || ${SUDO[@]+"${SUDO[@]}"} zypper --non-interactive install "${PACKAGES[@]}"
      ;;
  esac
}
