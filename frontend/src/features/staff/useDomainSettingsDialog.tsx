import { t } from "@lingui/core/macro";
import { useRef, useState, type ReactNode } from "react";

import { ConfirmDialog, Modal } from "../../components/ui";
import type { Action } from "../../components/ui/types";
import { DomainSettingsSection } from "./DomainSettingsSection";
import { AreaPricingSection } from "./areaPayments/AreaPricingSection";
import { DOMAIN_TITLES, type SettingsDomain } from "./domainSettingsApi";
import { PublicStatsSettingsPanel } from "../stats/settings/PublicStatsSettingsPanel";

/**
 * An overflow-menu entry plus its dialog, so a domain console mounts its settings with one
 * call: spread `action` into the header's `overflow` and render `dialog` once. `allowed` is
 * the caller's own gate for the domain action; the server re-checks it on every request.
 * `extra` adds the domain's own editors below the shared switches (Inventory: loan policy).
 * Decision 242(d): every area also shows its rate card and its read-only "Charging on/off" line.
 */
export function useDomainSettingsDialog(
  makerspaceId: number,
  domain: SettingsDomain,
  allowed = true,
  extra?: ReactNode,
  publicStats = false,
): { actions: Action[]; dialog: ReactNode } {
  // Decision 255: Settings › Areas links here with `?settings=open`, so the dialog opens on arrival.
  const [open, setOpen] = useState(() => new URLSearchParams(window.location.search).get("settings") === "open");
  const [leaving, setLeaving] = useState(false);
  const content = useRef<HTMLDivElement>(null);
  const title = DOMAIN_TITLES[domain];
  const close = () => {
    setOpen(false);
    const url = new URL(window.location.href);
    if (url.searchParams.get("settings") !== "open") return;
    url.searchParams.delete("settings");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  };
  // F35: the dialog never closes over unsaved edits; each editor marks its own with `data-settings-unsaved`.
  const requestClose = () => { if (content.current?.querySelector("[data-settings-unsaved]")) setLeaving(true); else close(); };
  return {
    actions: allowed ? [{ label: title, icon: "Settings", onClick: () => setOpen(true) }] : [],
    dialog: <><Modal open={open && allowed} title={title} size="xl" guardTyping={false} onClose={requestClose}>
      {open && allowed ? <div ref={content} className="contents"><DomainSettingsSection makerspaceId={makerspaceId} domain={domain} />
        <AreaPricingSection makerspaceId={makerspaceId} domain={domain} />{extra}
        {publicStats ? <PublicStatsSettingsPanel makerspaceId={makerspaceId} slug="" area={domain} /> : null}</div> : null}
    </Modal>
      <ConfirmDialog open={leaving} tone="danger" title={t`Close without saving?`} message={t`You have unsaved changes in these settings. They will be lost.`}
        confirmLabel={t`Discard changes`} cancelLabel={t`Keep editing`} onCancel={() => setLeaving(false)} onConfirm={() => { setLeaving(false); close(); }} /></>,
  };
}
