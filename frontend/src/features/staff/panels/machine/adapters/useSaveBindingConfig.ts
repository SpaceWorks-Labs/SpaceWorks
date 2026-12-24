import { useMutation, useQueryClient } from "@tanstack/react-query";

import { adapterKeys, adaptersApi, type AdapterSummary, type Binding, type SafetyConfig } from "./adaptersApi";

/**
 * Saves one target's whole safety config. It says which config the form was built on, so the server refuses the save
 * (`stale_version`) instead of putting back what a colleague changed (screens-02b-r3 F1). The answer replaces the stored
 * values on screen at once; a slow or failed reload must not show the old ones as saved (screens-02b-r2 F2).
 */
export function useSaveBindingConfig(makerspaceId: number, binding: Binding) {
  const client = useQueryClient();
  const details = [...adapterKeys.root(makerspaceId), "detail"];
  return useMutation({ mutationFn: (config: SafetyConfig) => adaptersApi.setConfig(binding.id, { ...config, expected_config: binding.config ?? {} }),
    onSuccess: async answer => {
      await client.cancelQueries({ queryKey: details });
      client.setQueriesData<AdapterSummary>({ queryKey: details }, row => row && { ...row,
        bindings: row.bindings.map(item => item.id === binding.id ? { ...item, config: answer.config, effective_config: answer.effective_config } : item) });
      void client.invalidateQueries({ queryKey: adapterKeys.root(makerspaceId) });
    } });
}
