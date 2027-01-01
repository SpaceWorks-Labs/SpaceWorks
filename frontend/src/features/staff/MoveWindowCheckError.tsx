import { t } from "@lingui/core/macro";

import { ErrorText } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import type { MoveWindow } from "./useMoveWindowClosed";

/** Said where the move is held back because the personal-data window could not be read. */
export function MoveWindowCheckError({ check }: { check: MoveWindow }) {
  if (!check.error) return null;
  return isRetryable(check.error)
    ? <ErrorText message={t`Couldn't load personal data access. Try again.`} onRetry={check.retry} />
    : <ErrorText message={t`This content is no longer available for your access.`} />;
}
