import { ph, plural, t } from "@lingui/core/macro";
import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { Callout } from "../../components/ui";
import { useIdleReset } from "./kioskSession";
import { markPublicDeskUsed, publicDeskPath, resetPublicDesk, skipLeaveQuestionOnReset } from "./publicDesk";

// A staffed station (`/kiosk/<uuid>`, with or without the space prefix) locks itself and keeps its unsent handovers.
const STATION = /^(\/m\/[^/]+)?\/kiosk\/[0-9a-f-]{36}\/?$/i;

/** On every page reached from the public desk, an idle person is signed out and the desk returns (decision 2207).
 *  The desk page itself shows its own countdown. */
export function PublicDeskIdleReset() {
  const { pathname } = useLocation();
  const desk = publicDeskPath();
  const active = Boolean(desk) && pathname !== desk && !STATION.test(pathname);
  useEffect(() => { if (active) markPublicDeskUsed(); }, [active]);
  useEffect(() => skipLeaveQuestionOnReset(), []);
  const { seconds, onKeep } = useIdleReset(active, null, () => { void resetPublicDesk(); });
  if (seconds === null) return null;
  return <div className="fixed inset-x-4 bottom-4 z-50 mx-auto max-w-xl rounded-xl bg-panel shadow-lg">
    {/* The ticking number is not live; one alert says it when the countdown starts, as in KioskLayout. */}
    <p role="alert" className="sr-only">{t`You are about to be signed out because nobody is using this screen. Choose Keep working to stay.`}</p>
    <Callout size="panel" tone="warn" lead={plural(ph({ seconds }), { one: "Signing out in # second.", other: "Signing out in # seconds." })}
      body={t`This is a shared screen. Anything you typed will be cleared.`} action={{ label: t`Keep working`, onClick: onKeep }} />
  </div>;
}
