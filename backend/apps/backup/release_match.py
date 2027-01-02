"""Which release a whole-server backup needs, and how to get it (superadmin-recovery F3).

The rule is the exact release, not only the same database schema: both restore preflights compare the
hash of the image's source files. The manifest names the release in ``build.git_describe``.
"""

import re

from django.utils.translation import gettext

from apps.backup.archive_metadata import build_info

_RELEASE = re.compile(r"(\d+)\.(\d+)\.(\d+)-main\.(\d+)\.[0-9a-f]{12}")
INSTALLER = "https://github.com/SpaceWorks-Labs/SpaceWorks/releases/latest/download/install.sh"


def _build(manifest):
    build = manifest.get("build") if isinstance(manifest, dict) else None
    return build if isinstance(build, dict) else {}


def _release(build):
    """The release as an operator types it, or "" for a source build or a damaged value."""
    value = build.get("git_describe")
    return value if isinstance(value, str) and _RELEASE.fullmatch(value) else ""


def _order(release):
    return tuple(int(part) for part in _RELEASE.fullmatch(release).groups())


def made_with(manifest):
    return _release(_build(manifest))


def restores_here(manifest):
    """True or False when both builds are known; None when that cannot be told."""
    archived, current = _build(manifest).get("source_hash"), build_info().get("source_hash")
    if not archived or not current or "unknown" in (archived, current):
        return None
    return archived == current


def command_for(manifest):
    """The one command that gets the needed release, or "" when it is here or not known.

    Updates only go forward, so an older release needs a new, empty server.
    """
    release, current = made_with(manifest), _release(build_info())
    if not release or restores_here(manifest) is not False:
        return ""
    if current and _order(release) > _order(current):
        return f"bash scripts/update.sh --version {release}"
    return f"curl -fsSL {INSTALLER} | sh -s -- --version {release}"


def refusal(manifest):
    """Plain words for a refused restore: the needed release and the command that gets it."""
    release, command = made_with(manifest), command_for(manifest)
    if not release:
        return gettext("A backup restores only on the exact release that made it. This one does not name its "
                       "release; look for it in your copy of .spaceworks-version. Backups made before 1.0.0 do not name it "
                       "and cannot be restored on 1.0.0 or newer; see \"A backup from 0.9.x\" in docs/runbooks/restore.md.")
    text = gettext("This backup was made with release %(release)s and restores only on exactly that release.") % {
        "release": release}
    if command.startswith("bash"):
        return f"{text} " + gettext("Update this server to it first: %(command)s") % {"command": command}
    if command:
        return f"{text} " + gettext(
            "Install it on a new, empty server: %(command)s (installed from a fork? Add --repo owner/name)") % {
            "command": command}
    return text
