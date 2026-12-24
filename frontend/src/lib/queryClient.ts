import { MutationCache, QueryClient } from "@tanstack/react-query";
import { isFormChanged, isVersionConflict } from "./api/errors";
import { onSessionCleared, type SessionContext } from "./api/sessionContext";

/**
 * UI-EDIT-B (decision 1121): a write refused because someone saved the same record first (`stale_version` and its
 * siblings, or a form whose questions changed) reloads every query on screen, so the next save carries the current version. Forms keep their draft in
 * component state, so the person's input survives the reload; the error copy says the latest version is loaded.
 */
export function reloadOnVersionConflict(client: QueryClient) {
  return (error: unknown) => {
    if (isVersionConflict(error) || isFormChanged(error)) void client.invalidateQueries();
  };
}

export const createQueryClient = () => {
  const client: QueryClient = new QueryClient({
    mutationCache: new MutationCache({ onError: error => reloadOnVersionConflict(client)(error) }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        retry: 1,
      },
    },
  });
  return client;
};

const clients = new Map<SessionContext, QueryClient>();
export function queryClientForContext(context: SessionContext) {
  if (!clients.has(context)) clients.set(context, createQueryClient());
  return clients.get(context)!;
}
export const queryClient = queryClientForContext("person");
onSessionCleared(context => clients.get(context)?.clear());
