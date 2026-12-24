import { t } from "@lingui/core/macro";
import type { ReactNode } from "react";

import { LogoLoader } from "../../components/LogoLoader";
import { ErrorText } from "../../components/ui/ErrorText";
import { isRetryable } from "../../lib/api/errors";

type SavedValues<T> = { data: T | undefined; isError: boolean; error: unknown; refetch: () => unknown };
const plainMessage = (error: unknown) => error instanceof Error ? error.message : t`Something went wrong.`;

/**
 * Decision 2194: a form exists only once the values it edits have loaded. While they load, or when they failed to
 * load, there is no form and so no Save that could write blank or default values over what is stored.
 */
export function LoadedForm<T>({ query, label, message = plainMessage, children }: {
  query: SavedValues<T>; label?: string; message?: (error: unknown) => string; children: (saved: T) => ReactNode;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.isError) return <ErrorText message={message(query.error)} onRetry={isRetryable(query.error) ? () => { void query.refetch(); } : undefined} />;
  return <LogoLoader label={label ?? t`Loading…`} size={48} className="min-h-16 py-3" />;
}
