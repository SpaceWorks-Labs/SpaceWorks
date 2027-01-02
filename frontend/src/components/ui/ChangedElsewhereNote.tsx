import { t } from "@lingui/core/macro";

import { LiveStatus } from "./LiveStatus";

/** Says that a typed field was also changed by someone else. Not shown while this form's own save is running. */
export function ChangedElsewhereNote({ show }: { show: boolean }) {
  return show ? <LiveStatus className="text-sm text-warn-ink">{t`This changed elsewhere while you were editing. Your text is kept, and saving replaces the other change.`}</LiveStatus> : null;
}
