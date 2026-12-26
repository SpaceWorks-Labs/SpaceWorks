import type { QueryClient } from "@tanstack/react-query";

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
  return job.finally(() => { starts.onTheirWay.delete(job); });
}
