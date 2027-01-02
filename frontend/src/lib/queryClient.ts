import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import type { Makerspace } from "../generated/api";
import { isFormChanged, isUnitLimited, isVersionConflict } from "./api/errors";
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

/**
 * A refusal that says "limited to one unit" while the console still shows this person as whole-space: their role was
 * narrowed while it was open, so the list of spaces (which carries the flag) is read again (backend-B15-r5 F2).
 * Nothing is read again once every space is flagged, so a refusal cannot loop.
 */
export function rereadUnitLimit(client: QueryClient) {
  return (error: unknown) => {
    if (!isUnitLimited(error)) return;
    const spaces = client.getQueryData<Pick<Makerspace, "staff_limited">[]>(["staff", "makerspaces"]);
    if (Array.isArray(spaces) && spaces.some(space => !space.staff_limited)) void client.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
  };
}

export const createQueryClient = () => {
  const client: QueryClient = new QueryClient({
    queryCache: new QueryCache({ onError: error => rereadUnitLimit(client)(error) }),
    mutationCache: new MutationCache({ onError: error => { reloadOnVersionConflict(client)(error); rereadUnitLimit(client)(error); } }),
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
