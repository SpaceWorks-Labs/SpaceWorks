import { StructuredApiError } from "../../../../../lib/api/errors";
import { adaptersApi, type AdapterCommand } from "./adaptersApi";

const EVERY_MS = 3_000;
/** No word from the bridge within this time counts as "it did not arrive". */
const CONFIRM_MS = 30_000;
export type CommandEnd = { status: "succeeded" | "failed" | "expired" | "silent"; code: string };

const sleep = (ms: number) => new Promise<void>(resolve => { setTimeout(resolve, ms); });

/**
 * How a sent command ended at the bridge (screens-02b-r5 F3). The answer to a request only says that the command is in
 * the queue. `null`: nobody waits for it any more (`wanted`), or the person signed out.
 */
export async function commandEnd(adapterId: string, sent: AdapterCommand, wanted: () => boolean = () => true): Promise<CommandEnd | null> {
  let over = false;
  const look = async (): Promise<CommandEnd | null> => {
    let row: AdapterCommand | undefined = sent;
    while (!over && wanted()) {
      if (row?.status === "succeeded" || row?.status === "failed" || row?.status === "expired") return { status: row.status, code: row.result_code };
      await sleep(EVERY_MS);
      if (over || !wanted()) break;
      try { row = (await adaptersApi.commands(adapterId)).find(item => item.id === sent.id); }
      catch (error) { if (error instanceof StructuredApiError && error.status === 401) return null; } // anything else: ask again
    }
    return null;
  };
  const end = await Promise.race([look(), sleep(CONFIRM_MS).then((): CommandEnd => ({ status: "silent", code: "" }))]);
  over = true;
  return wanted() ? end : null;
}
