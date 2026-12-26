import { useQuery } from "@tanstack/react-query";

import type { BookableSpaceAdmin, InventoryProductAdmin } from "../../../generated/api";
import { staffRequest } from "../../../lib/api";
import { collectPublicPages } from "../../../lib/collectPublicPages";
import type { PaginatedResponse } from "../../../types/inventory";
import { getMachines } from "../machinesApi/machines";
import type { SubjectType } from "./repairsApi";

export type SubjectOption = { id: number; label: string };

const everyRow = (path: string) => collectPublicPages(page => staffRequest<PaginatedResponse<Pick<InventoryProductAdmin | BookableSpaceAdmin, "id" | "name">>>(`${path}&page=${page}`));

/** What a repair job or a schedule can be about: this space's machines, items or rooms. */
export function useSubjectOptions(makerspaceId: number, type: SubjectType, on = true): { options: SubjectOption[]; loading: boolean; error: unknown; retry: () => void } {
  const machines = useQuery({ queryKey: ["repairs", "subjects", "machines", makerspaceId], enabled: on && type === "machine",
    queryFn: () => getMachines(makerspaceId) });
  const items = useQuery({ queryKey: ["repairs", "subjects", "items", makerspaceId], enabled: on && type === "inventory_product",
    queryFn: () => everyRow(`/admin/makerspace/${makerspaceId}/inventory?page_size=1000`) });
  const rooms = useQuery({ queryKey: ["repairs", "subjects", "rooms", makerspaceId], enabled: on && type === "bookable_space",
    queryFn: () => everyRow(`/admin/makerspaces/${makerspaceId}/spaces/?page_size=200`) });
  const query = type === "machine" ? machines : type === "bookable_space" ? rooms : items;
  const failed = { error: query.error, retry: () => { void query.refetch(); } };
  if (type === "machine") return { ...failed, loading: machines.isLoading,
    options: (machines.data?.results ?? []).map(row => ({ id: row.id, label: `${row.name} · ${row.machine_type.name}` })) };
  if (type === "bookable_space") return { ...failed, loading: rooms.isLoading,
    options: (rooms.data ?? []).map(row => ({ id: row.id, label: row.name })) };
  return { ...failed, loading: items.isLoading, options: (items.data ?? []).map(row => ({ id: row.id, label: row.name })) };
}
