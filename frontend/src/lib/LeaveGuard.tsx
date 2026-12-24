import { t } from "@lingui/core/macro";
import { useEffect, useState, useSyncExternalStore } from "react";
import { useBlocker, type BlockerFunction } from "react-router-dom";

import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { hasUnsavedWork, isPersonMoving, leaveAgreed, leavesEditor, markPersonMove, subscribeUnsavedWork } from "./unsavedWork";

/** A save that navigates in the same tick reports "saved" a moment later; the question waits that long. */
const SAVE_SETTLES_MS = 60;

const shouldHold: BlockerFunction = ({ currentLocation, nextLocation, historyAction }) =>
  hasUnsavedWork() && !leaveAgreed() && leavesEditor(currentLocation, nextLocation, historyAction === "POP" || isPersonMoving());

/**
 * The one question before unsaved work is lost by a move inside the app: Back, Forward, a link, the command palette, a
 * space switch (decision 2270). Mount once inside the app's router. The router allows a single blocker, so editors
 * never make their own; they call `useUnsavedWork`. If the work is saved or the session ends while a move is held,
 * nothing is left to lose and the move goes on by itself.
 */
export function LeaveGuard() {
  const blocker = useBlocker(shouldHold);
  const unsaved = useSyncExternalStore(subscribeUnsavedWork, hasUnsavedWork);
  const [asking, setAsking] = useState(false);
  const held = blocker.state === "blocked";

  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Element && event.target.closest("a[href]")) markPersonMove();
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);
  useEffect(() => {
    if (blocker.state !== "blocked") { setAsking(false); return; }
    if (!unsaved) { blocker.proceed(); return; }
    const timer = setTimeout(() => setAsking(true), SAVE_SETTLES_MS);
    return () => clearTimeout(timer);
  }, [blocker, unsaved]);

  return <ConfirmDialog open={held && asking} tone="danger" title={t`Leave without saving?`}
    message={t`You have unsaved changes on this page. They will be lost.`} confirmLabel={t`Leave page`} cancelLabel={t`Keep editing`}
    onCancel={() => blocker.reset?.()} onConfirm={() => blocker.proceed?.()} />;
}
