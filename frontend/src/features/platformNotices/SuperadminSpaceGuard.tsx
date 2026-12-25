import { t } from "@lingui/core/macro";
import { useEffect } from "react";
import { Icon } from "../../components/ui";
import { toneSurfaceClasses } from "../../components/ui/tones";
import { isMachineStop } from "../../lib/api/machineStop";
import { setStaffWriteGuard } from "../../lib/api/requests";
import type { NoticeSpace } from "./platformNoticesApi";

const ACKNOWLEDGED_FOR_MS = 10 * 60_000;
const acknowledged = new Map<number, number>();

export function superadminWarning(notice: NoticeSpace) {
  const name = notice.name;
  return notice.state === "read_only"
    ? t`You are acting as the platform superadmin in ${name}, which is read-only. Your changes are allowed and recorded in the audit log.`
    : t`You are acting as the platform superadmin in ${name}, which is paused. Your changes are allowed and recorded in the audit log.`;
}

/** The browser's own confirm takes one text, so each state is one whole message for translators. */
function confirmText({ name, state }: NoticeSpace) {
  return state === "read_only"
    ? t`You are acting as the platform superadmin in ${name}, which is read-only. Your changes are allowed and recorded in the audit log.

Continue with this change?`
    : t`You are acting as the platform superadmin in ${name}, which is paused. Your changes are allowed and recorded in the audit log.

Continue with this change?`;
}

/** Asks once per space every ten minutes; the platform controls and the person's own account settings never ask. */
export function superadminWriteGuard(notice: NoticeSpace, confirm: (message: string) => boolean = window.confirm.bind(window)) {
  return (path: string, _method?: string, body?: unknown) => {
    if (path.startsWith("/admin/platform/") || path === "/auth/me") return true;
    // Stopping a machine is never asked about (decision 2328).
    if (isMachineStop(path, body)) return true;
    const at = acknowledged.get(notice.id);
    if (at !== undefined && Date.now() - at < ACKNOWLEDGED_FOR_MS) return true;
    const ok = confirm(confirmText(notice));
    if (ok) acknowledged.set(notice.id, Date.now());
    return ok;
  };
}

export function resetSuperadminAcknowledgements() {
  acknowledged.clear();
}

/**
 * #195 (#110/#190): nothing is switched off for the superadmin, so writes in a paused or read-only
 * space are allowed (and audited by the server). The console says so plainly and confirms first.
 */
export function SuperadminSpaceGuard({ notice }: { notice?: NoticeSpace }) {
  useEffect(() => {
    if (!notice) return undefined;
    setStaffWriteGuard(superadminWriteGuard(notice));
    return () => setStaffWriteGuard(null);
  }, [notice]);
  if (!notice) return null;
  return <div role="alert" className={`mb-4 flex min-w-0 items-start gap-3 rounded-xl border p-4 ${toneSurfaceClasses.warn}`}>
    <Icon name="TriangleAlert" />
    <p className="min-w-0 flex-1 text-sm [overflow-wrap:anywhere]"><strong>{superadminWarning(notice)}</strong> {t` You will be asked to confirm before your first change.`}</p>
  </div>;
}
