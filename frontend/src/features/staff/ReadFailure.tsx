import { ErrorBlock } from "../../components/ui";

/** Only a refusal means "not for your access"; any other failed read can be tried again. */
export const refused = (error: unknown) => [401, 403, 404].includes((error as { status?: number } | null)?.status ?? 0);

/** screens-01a F21: a refusal says who may see this, any other failure offers Retry. */
export function ReadFailure({ error, denied, resource, onRetry }: {
  error: unknown; denied: string; resource?: string; onRetry: () => unknown;
}) {
  if (!error) return null;
  return refused(error) ? <p role="alert">{denied}</p> : <ErrorBlock error={error} resource={resource} onRetry={() => { void onRetry(); }} />;
}
