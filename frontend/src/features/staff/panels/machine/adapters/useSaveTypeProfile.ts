import { useMutation, useQueryClient } from "@tanstack/react-query";

import { adapterKeys, adaptersApi, type TypeProfile } from "./adaptersApi";

/** The answer goes into the cache at once: a slow or failed reload must not bring the old safety values back (screens-02b-r2 F2). */
export function useSaveTypeProfile(makerspaceId: number, typeId: number) {
  const client = useQueryClient();
  const key = adapterKeys.profile(makerspaceId, typeId);
  return useMutation({ mutationFn: (config: TypeProfile & { expected_updated_at: string | null }) => adaptersApi.setProfile(makerspaceId, typeId, config),
    onSuccess: async answer => {
      await client.cancelQueries({ queryKey: key });
      client.setQueryData(key, answer);
      // Targets show the type's values as their own effective ones.
      void client.invalidateQueries({ queryKey: adapterKeys.root(makerspaceId) });
    } });
}
