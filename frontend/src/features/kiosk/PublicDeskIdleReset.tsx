import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { useIdleReset } from "./kioskSession";
import { isStationPath, markPublicDeskUsed, publicDeskPath, resetPublicDesk, skipLeaveQuestionOnReset } from "./publicDesk";
import { SharedScreenWarning } from "./SharedScreenWarning";

/** On every page reached from the public desk, an idle person is signed out and the desk returns (decision 2207).
 *  The desk page itself runs its own countdown, with the same warning. */
export function PublicDeskIdleReset() {
  const { pathname } = useLocation();
  const desk = publicDeskPath();
  const active = Boolean(desk) && pathname !== desk && !isStationPath(pathname);
  useEffect(() => { if (active) markPublicDeskUsed(); }, [active]);
  useEffect(() => skipLeaveQuestionOnReset(), []);
  const { seconds, onKeep } = useIdleReset(active, null, () => { void resetPublicDesk(); }, true);
  return seconds === null ? null : <SharedScreenWarning seconds={seconds} onKeep={onKeep} />;
}
