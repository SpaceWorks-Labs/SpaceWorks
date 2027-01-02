import { useQuery } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";

export type ScopeOption = { id: number; name: string };

export type ScopeOptions = {
  machineTypes: ScopeOption[];
  machines: ScopeOption[];
  categories: ScopeOption[];
  /** Still loading: the choice may yet appear, so a save would be a guess. */
  loading?: boolean;
  /** The lists could not be read. Saving now would store "everything" without the person choosing it. */
  error?: unknown;
  retry?: () => void;
};

type Listed = { results: ScopeOption[]; next?: string | null } | ScopeOption[];

/** Every page of one list, so a large space can name its last machine as easily as its first. */
async function everyOption(path: string): Promise<ScopeOption[]> {
  const all: ScopeOption[] = [];
  try {
    for (let page = 1; ; page += 1) {
      const answer = await staffRequest<Listed>(page === 1 ? path : `${path}?page=${page}`);
      if (Array.isArray(answer)) return answer;
      all.push(...answer.results);
      if (!answer.next) return all;
    }
  } catch (error) {
    // Refused means this person or space has no such list (the area is off): nothing to limit by. An outage is not that.
    const status = (error as { status?: number } | null)?.status;
    if (status === 403 || status === 404) return [];
    throw error;
  }
}

/**
 * Scope targets a room or rule can name. Each list is optional — a makerspace with no
 * machines simply gets no machine column rather than an empty picker.
 */
export function useScopeOptions(makerspaceId: number, enabled = true): ScopeOptions {
  const machineTypes = useQuery({ queryKey: ["machine-types", makerspaceId, "scope"], enabled,
    queryFn: () => everyOption(`/admin/makerspace/${makerspaceId}/machine-types`) });
  const machines = useQuery({ queryKey: ["machines", makerspaceId, "scope"], enabled,
    queryFn: () => everyOption(`/admin/makerspace/${makerspaceId}/machines`) });
  const categories = useQuery({ queryKey: ["categories", makerspaceId, "scope"], enabled,
    queryFn: () => everyOption(`/admin/makerspace/${makerspaceId}/categories`) });
  const failed = [machineTypes, machines, categories].filter((query) => query.isError);

  return {
    machineTypes: machineTypes.data ?? [],
    machines: machines.data ?? [],
    categories: categories.data ?? [],
    loading: [machineTypes, machines, categories].some((query) => query.isLoading),
    error: failed[0]?.error,
    retry: () => { failed.forEach((query) => { void query.refetch(); }); },
  };
}
