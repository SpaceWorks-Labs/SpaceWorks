import { t } from "@lingui/core/macro";
import { CenteredCardLayout } from "../../components/layouts";
import type { Action } from "../../components/ui";
import { WokuPose } from "../../components/delight/WokuPose";
import { PausedCopyHint } from "./OperatorContact";

/** English source text, kept for tests and the server's generic reason; render through `t`, never these constants. */
export const PAUSED_TITLE = "This space is paused";
export const GENERIC_PAUSE_REASON = "This space is paused by the platform operator.";

/**
 * What every surface of a suspended space shows instead of its content: the generic reason only (the
 * operator's private reason never reaches members or staff), and a way out.
 */
export function PausedSpacePage({ name, reason, primary, escape }: { name?: string; reason?: string; primary: Action; escape?: Action }) {
  return <CenteredCardLayout state={{ status: "ready" }} media={{ icon: "CircleSlash", tone: "neutral" }} eyebrow={name}
    title={t`This space is paused`} body={<>
      {/* UX-D: members see this page, so the generic copy is translated; an operator-written reason shows as written. */}
      <p>{reason && reason !== GENERIC_PAUSE_REASON ? reason : t`This space is paused by the platform operator.`}</p>
      <p className="mt-2">{t`Nothing here is deleted. Check back later, or contact the space if you need something urgently.`}</p>
      <PausedCopyHint />
    </>} primary={primary} escape={escape} mascot={<WokuPose pose="nothing-here" />} />;
}
