import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useRef, useState } from "react";

import { ConfirmDialog } from "../../components/ui";
import { useTransitionNavigate } from "../../lib/motion";

const MARK = "[data-settings-unsaved]";

/**
 * One guard for every settings page (screens-01b F7). An editor with unsaved input renders `data-settings-unsaved`
 * (SettingsActions); while one is on the page, any in-app link asks first: the settings menu, the sidebar, an area
 * console link or "View public site". A reload or a closed tab gets the browser's own question.
 * `canLeave` is for moves that are not links, such as the phone's page select.
 */
export function useUnsavedSettingsGuard() {
  const content = useRef<HTMLDivElement>(null);
  const [leaveTo, setLeaveTo] = useState<string | null>(null);
  const navigate = useTransitionNavigate();
  const canLeave = useCallback((to: string) => {
    if (!content.current?.querySelector(MARK)) return true;
    setLeaveTo(to);
    return false;
  }, []);
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!link || link.hasAttribute("download") || (link.target && link.target.toLowerCase() !== "_self")) return;
      const { origin, pathname, search } = window.location;
      if (link.origin !== origin || (link.pathname === pathname && link.search === search)) return;
      if (canLeave(link.pathname + link.search + link.hash)) return;
      // Captured before the router sees the click; the dialog navigates if the person agrees.
      event.preventDefault();
      event.stopPropagation();
    };
    const onUnload = (event: BeforeUnloadEvent) => {
      if (content.current?.querySelector(MARK)) { event.preventDefault(); event.returnValue = ""; }
    };
    document.addEventListener("click", onClick, true);
    window.addEventListener("beforeunload", onUnload);
    return () => { document.removeEventListener("click", onClick, true); window.removeEventListener("beforeunload", onUnload); };
  }, [canLeave]);
  const dialog = <ConfirmDialog open={leaveTo !== null} tone="danger" title={t`Leave without saving?`}
    message={t`You have unsaved changes on this page. They will be lost.`} confirmLabel={t`Leave page`} cancelLabel={t`Keep editing`}
    onCancel={() => setLeaveTo(null)} onConfirm={() => { const to = leaveTo; setLeaveTo(null); if (to) navigate(to); }} />;
  return { content, canLeave, dialog };
}
