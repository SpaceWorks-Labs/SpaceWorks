import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../lib/api";
import { patch, post, type Page } from "./parityRequest";

/** Decision 949: Supabase/Firebase take one public input and the server derives issuer, JWKS and client id. */
export type OidcProviderKind = "oidc" | "supabase" | "firebase" | "clerk";
export type OidcProvider = {
  id: number; slug: string; display_name: string; issuer: string; jwks_url: string; client_id: string;
  is_enabled: boolean; allow_auto_link: boolean; created_at: string; updated_at: string;
  kind?: OidcProviderKind; hosted_project?: string; firebase_api_key?: string; firebase_auth_domain?: string;
  upstream_providers?: string[];
  /** Clerk only; the secret is write-only, the server just says whether one is stored. */
  client_secret_set?: boolean;
};
export type OidcProviderBody = Omit<OidcProvider, "id" | "created_at" | "updated_at" | "client_secret_set"> & { client_secret?: string; clear_client_secret?: boolean };

const BASE = "/admin/platform/oidc-providers";
const key = ["platform-oidc-providers"] as const;

export function useOidcProviders(page: number) {
  return useQuery({ queryKey: [...key, page], queryFn: () => staffRequest<Page<OidcProvider>>(`${BASE}?page=${page}`, {}, "platform") });
}

export function useCreateOidcProvider() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: OidcProviderBody) => post<OidcProvider>(BASE, body),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
}

/** Partial change; there is no delete, because linked sign-ins name the provider. */
export function useUpdateOidcProvider(id: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<OidcProviderBody>) => patch<OidcProvider>(`${BASE}/${id}`, body),
    onSuccess: () => client.invalidateQueries({ queryKey: key }),
  });
}
