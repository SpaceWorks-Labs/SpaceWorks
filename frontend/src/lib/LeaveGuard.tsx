import { t } from "@lingui/core/macro";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useBlocker, useLocation, useNavigate, type BlockerFunction } from "react-router-dom";

import { ConfirmDialog } from "../components/ui/ConfirmDialog";
import { historyIndex } from "./historyIndex";
import { agreeToLeave, answerLeaveThen, hasUnsavedWork, isPersonMoving, leaveAgreed, leavesEditor, markPersonMove, subscribeUnsavedWork } from "./unsavedWork";

/** A save that navigates in the same tick reports "saved" a moment later; the question waits that long. */
const SAVE_SETTLES_MS = 60;

const shouldHold: BlockerFunction = ({ currentLocation, nextLocation, historyAction }) =>
  hasUnsavedWork() && !leaveAgreed() && leavesEditor(currentLocation, nextLocation, historyAction === "POP" || isPersonMoving());

/**
 * The one question before unsaved work is lost by a move inside the app: Back, Forward, a link, the command palette, a
 * space switch (decision 2270). Mount once inside the app's router. The router allows a single blocker, so editors
 * never make their own; they call `useUnsavedWork`, and `leaveThen` for a change that is not a move. If the work is saved or the session ends while a move is held,
 * nothing is left to lose and the move goes on by itself.
 */
export function LeaveGuard() {
  const blocker = useBlocker(shouldHold);
  const unsaved = useSyncExternalStore(subscribeUnsavedWork, () => hasUnsavedWork());
  const [asking, setAsking] = useState(false);
  const [change, setChange] = useState<{ go: () => void; stay?: () => void; message?: string } | null>(null);
  const held = blocker.state === "blocked";
  const location = useLocation();
  const navigate = useNavigate();
  /** Where the page on screen stands in the browser's history. */
  const own = useRef<number | undefined>(undefined);
  useEffect(() => { own.current = historyIndex(); }, [location]);
  /** Two quick Back presses can leave the address on another entry than the page on screen (leave-guard-r3 F6): how far? */
  const astray = () => (own.current ?? 0) - (historyIndex() ?? own.current ?? 0);
  // The held move, once nothing holds it. From an address that went astray it would count from the wrong entry, so the
  // page the browser already shows in its address bar is opened instead.
  const goOn = useCallback(() => {
    if (!astray()) { blocker.proceed?.(); return; }
    blocker.reset?.();
    const { pathname, search, hash } = window.location;
    void navigate({ pathname, search, hash }, { replace: true, state: (window.history.state as { usr?: unknown } | null)?.usr });
  }, [blocker, navigate]);
  const stay = () => {
    const steps = astray();
    blocker.reset?.();
    if (steps) window.history.go(steps);
  };

  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Element && event.target.closest("a[href]")) markPersonMove();
    };
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, []);
  useEffect(() => answerLeaveThen(setChange), []);
  // The text was saved, or its screen went away, while the question was open: nothing left to ask about.
  useEffect(() => { if (change && !unsaved) { setChange(null); change.go(); } }, [change, unsaved]);
  useEffect(() => {
    if (blocker.state !== "blocked") { setAsking(false); return; }
    if (!unsaved) { goOn(); return; }
    const timer = setTimeout(() => setAsking(true), SAVE_SETTLES_MS);
    return () => clearTimeout(timer);
  }, [blocker, goOn, unsaved]);

  const leave = () => {
    // The person answered once. Analytics may turn this move into a full page load, which must not ask again.
    agreeToLeave();
    if (change) { setChange(null); change.go(); } else goOn();
  };
  return <ConfirmDialog open={change !== null || (held && asking)} tone="danger" title={t`Leave without saving?`}
    message={change?.message ?? t`You have unsaved changes on this page. They will be lost.`} confirmLabel={t`Leave page`} cancelLabel={t`Keep editing`}
    onCancel={() => { if (change) { setChange(null); change.stay?.(); } else stay(); }} onConfirm={leave} />;
}
