import type { QueryClient } from "@tanstack/react-query";

import { getMachineTypePricing, machineKeys, type MachineTypePricing } from "../../machinesApi";

/** The answer of a price save goes into the cache: a slow or failed reload must not bring the old price back (screens-02b-r2 F2). */
export async function storeTypePricing(client: QueryClient, makerspaceId: number, result: MachineTypePricing) {
  const key = machineKeys.pricing(makerspaceId);
  await client.cancelQueries({ queryKey: key });
  client.setQueryData<Awaited<ReturnType<typeof getMachineTypePricing>>>(key, now => now && {
    ...now, results: [...now.results.filter(item => item.machine_type_id !== result.machine_type_id), result] });
  void client.invalidateQueries({ queryKey: key });
}
