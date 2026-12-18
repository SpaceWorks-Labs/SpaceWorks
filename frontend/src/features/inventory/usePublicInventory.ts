import { useQuery } from "@tanstack/react-query";

import { useOptionalTenant } from "../../lib/tenant";
import { bootstrapTenant } from "../../lib/api";
import {
  fetchPublicCategories,
  fetchPublicInventory,
  fetchPublicMakerspaces,
  publicCategoriesKey,
  publicInventoryKey,
  publicMakerspacesKey,
} from "./api";

export function usePublicMakerspaces() {
  return useQuery({
    queryKey: publicMakerspacesKey,
    queryFn: fetchPublicMakerspaces,
  });
}

export function usePublicInventory(
  slug: string,
  page: number,
  query: string,
  category = "",
  sort = "name",
  enabled = true,
) {
  return useQuery({
    queryKey: publicInventoryKey(slug, page, query, category, sort),
    queryFn: () => fetchPublicInventory(slug, page, query, category, sort),
    enabled: enabled && Boolean(slug),
    placeholderData: (previousData, previousQuery) => previousQuery?.queryKey[1] === slug && previousQuery.queryKey[3] === query
      && previousQuery.queryKey[4] === category && previousQuery.queryKey[5] === sort ? previousData : undefined,
  });
}

export function usePublicCategories(slug: string) {
  return useQuery({
    queryKey: publicCategoriesKey(slug),
    queryFn: () => fetchPublicCategories(slug),
    enabled: Boolean(slug),
  });
}

export function useTenantBootstrap(slug: string, enabled = true) {
  const tenant = useOptionalTenant();
  const local = tenant?.mode === "single" && !enabled ? tenant : null;
  const query = useQuery({
    queryKey: ["tenant-bootstrap", slug],
    queryFn: () => bootstrapTenant({ slug }),
    enabled: enabled && Boolean(slug),
  });
  return local?.bootstrapQuery ?? query;
}
