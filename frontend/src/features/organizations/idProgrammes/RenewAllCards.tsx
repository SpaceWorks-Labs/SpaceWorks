// "Renew all approved cards": the server renews a batch per request and says how many are left.
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { ConfirmDialog, ErrorBlock } from "../../../components/ui";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useRenewAll } from "./api";

export function RenewAllCards({ programmeId, approved }: { programmeId: number; approved: number }) {
  const renew = useRenewAll(programmeId);
  const [asking, setAsking] = useState(false);
  const [done, setDone] = useState<number | null>(null);
  const live = useRef(true);
  useEffect(() => { live.current = true; return () => { live.current = false; }; }, []);

  const start = () => {
    setAsking(false);
    setDone(0);
    renew.mutate({ onBatch: setDone, wanted: () => live.current });
  };
  return <>
    <button type="button" className="desk-button min-h-11" disabled={renew.isPending} onClick={() => setAsking(true)}>
      {t({ id: "idProgrammes.renewAll.action", message: "Renew all approved cards…" })}</button>
    {done !== null ? <LiveStatus className="text-sm text-muted">{renew.isPending
      ? t({ id: "idProgrammes.renewAll.progress", message: `Renewing: ${ph({ done })} done so far.` })
      : plural(ph({ done }), { one: "# card renewed.", other: "# cards renewed." })}</LiveStatus> : null}
    {renew.error ? <ErrorBlock error={renew.error} /> : null}
    <ConfirmDialog open={asking} title={plural(ph({ approved }), { one: "Renew # approved card?", other: "Renew all # approved cards?" })}
      message={t({ id: "idProgrammes.renewAll.message", message: "Each card gets a new end date. Cards renewed within the last hour are left as they are." })}
      confirmLabel={t({ id: "idProgrammes.renewAll.confirm", message: "Renew cards" })}
      onCancel={() => setAsking(false)} onConfirm={start} />
  </>;
}
