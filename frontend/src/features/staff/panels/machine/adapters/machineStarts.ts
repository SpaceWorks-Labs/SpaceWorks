import type { QueryClient } from "@tanstack/react-query";

import { StructuredApiError } from "../../../../../lib/api/errors";
import type { PrinterBinding } from "../integrations/printerApi";
import type { Binding as AdapterBinding, AdapterSummary, Page } from "./adaptersApi";

/**
 * The starts of one machine that have no answer yet, whichever part of the page sent them: "Resume" and "Power on", a
 * job sent to its adapter, a job sent to its printer. Such a start can reach the server after a stop, so every stop
 * reads them here and is sent once more behind them (`stopLast`, screens-02b-r6 F2).
 */
type Starts = { onTheirWay: Set<Promise<unknown>>; /** How many were ever sent: a stop is not repeated after a newer start. */ sent: number };
const byClient = new WeakMap<QueryClient, Map<string, Starts>>();

/** One key per machine, because a machine can have more than one adapter and a printer. */
export const machineKey = (binding: { id: string; machine_id: number | null }) => binding.machine_id === null ? `binding:${binding.id}` : `machine:${binding.machine_id}`;

export function startsOf(client: QueryClient, machine: string): Starts {
  let machines = byClient.get(client);
  if (!machines) byClient.set(client, machines = new Map());
  let starts = machines.get(machine);
  if (!starts) machines.set(machine, starts = { onTheirWay: new Set(), sent: 0 });
  return starts;
}

/** Every request that makes a machine start goes through here. */
export function sendStart<T>(client: QueryClient, machine: string, request: () => Promise<T>): Promise<T> {
  const starts = startsOf(client, machine);
  starts.sent += 1;
  const job = request();
  starts.onTheirWay.add(job);
  return job.catch((error: unknown) => {
    // Refused because of a stop or a tag-out this screen did not know: read the screens again, so that the next press knows it.
    if (error instanceof StructuredApiError && (error.code === "machine_stopped" || error.code === "machine_tagged_out")) {
      for (const queryKey of [["device-adapters"], ["printer-bindings"]]) void client.invalidateQueries({ queryKey });
    }
    throw error;
  }).finally(() => { starts.onTheirWay.delete(job); });
}

/**
 * A stop this tab sent is one it knows: without this, the next start would be refused until the screens are read
 * again (decision 2411). It is written into what was read, so a later read simply replaces it.
 */
export function noteStop(client: QueryClient, makerspaceId: number, binding: { id: string; machine_id: number | null }, stopId: string) {
  const machine = machineKey(binding);
  const mark = <T extends AdapterBinding | PrinterBinding>(row: T): T =>
    machineKey({ id: row.id, machine_id: "machine_id" in row ? row.machine_id : row.machine }) === machine ? { ...row, last_stop_id: stopId } : row;
  const adapter = (row: AdapterSummary) => ({ ...row, bindings: row.bindings.map(mark) });
  client.setQueriesData({ queryKey: ["device-adapters", makerspaceId, "detail"] }, (old: AdapterSummary | undefined) => old && adapter(old));
  client.setQueriesData({ queryKey: ["device-adapters", makerspaceId, "list"] },
    (old: Page<AdapterSummary> | undefined) => old && { ...old, results: old.results.map(adapter) });
  // A printer's binding is another row of the same machine.
  if (binding.machine_id !== null) client.setQueriesData({ queryKey: ["printer-bindings", makerspaceId] }, (old: PrinterBinding[] | undefined) => old?.map(mark));
  // Read again at once: only the server knows of a stop of somebody else that this one now covers.
  for (const queryKey of [["device-adapters", makerspaceId, "detail"], ["device-adapters", makerspaceId, "list"], ["printer-bindings", makerspaceId]]) {
    void client.invalidateQueries({ queryKey });
  }
}
