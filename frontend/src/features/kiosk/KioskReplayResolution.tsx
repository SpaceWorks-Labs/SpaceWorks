import { t } from "@lingui/core/macro";
import { useState } from "react";
import type { RecoveryReplay } from "./useKioskReplays";
import { useResolveReplay } from "./useKioskReplays";
import { Field } from "../../components/ui";
import { BoxArt } from "../../components/BoxSpinner";

// Public Station credentials are entered for the current channel, never returned
// from historical recovery data. The Station flow obtains a fresh human lease.
export function KioskReplayResolution({ row }: { row: RecoveryReplay }) {
  const [confirm, setConfirm] = useState(false);
  const [correct, setCorrect] = useState(false);
  const [stationUrl, setStationUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const mutation = useResolveReplay(row.makerspace_id);
  if (row.resolution_code) return null;
  // A queued return that met a return entered meanwhile: staff say whether it is the same one (offline-423).
  const meanwhile = row.failure_code === "return_recorded_meanwhile";

  function openStation() {
    try {
      const url = new URL(stationUrl, window.location.origin);
      if (url.origin !== window.location.origin || !/^\/(?:m\/[^/]+\/)?kiosk\/[^/]+\/?$/.test(url.pathname)) {
        throw new Error(t`Enter the handover station address from this site.`);
      }
      url.search = new URLSearchParams({ recovery: row.id }).toString();
      url.hash = "";
      window.location.assign(url.toString());
    } catch { setError(t`Enter the handover station address from this site. Copy it from the station's address bar or its link in the staff console.`); }
  }
  return <div className="mt-3 grid gap-3">
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button" aria-expanded={confirm} disabled={mutation.isPending} onClick={() => setConfirm(true)}>{meanwhile ? t({ id: "offline423.already", message: "Already entered" }) : t`Acknowledge — no change occurred`}</button>
      <button type="button" className="desk-button" aria-expanded={correct} onClick={() => setCorrect(true)}>{meanwhile ? t({ id: "offline423.another", message: "It is another part" }) : t`Correct online`}</button>
    </div>
    {confirm ? <section className="grid gap-2" aria-label={t`Confirm no physical change`}>
      <p className="text-sm">{meanwhile
        ? t({ id: "offline423.already_confirm", message: "Confirm that the entry above is this same return. The queued entry is cleared and nothing else is recorded. Its photo stays with this record." })
        : t`Confirm you verified that no physical change occurred. This records review only and does not alter inventory, the request or the failed evidence.`}</p>
      <button type="button" className="desk-button-primary" disabled={mutation.isPending} onClick={() => {
        setError(null);
        mutation.mutate({ id: row.id, resolution_code: "acknowledged_no_change" }, {
          onSuccess: () => setConfirm(false), onError: (failure) => setError(failure.message),
        });
      }}>{mutation.isPending ? <><BoxArt size={16} mono />{t`Recording review…`}</> : t`Confirm acknowledgement`}</button>
      <button type="button" className="desk-button" disabled={mutation.isPending} onClick={() => setConfirm(false)}>{t`Cancel`}</button>
    </section> : null}
    {correct ? <section className="grid gap-2" aria-label={t`Correct this handover online`}>
      {!row.recovery_request_id && !row.recovery_loan_id ? <p className="text-sm">{t`This attempt has no retained subject identity. Staff must inspect the physical handover; a successful replacement cannot be linked safely. Acknowledge only after verifying no change.`}</p> : <>
        <p className="text-sm">{t`Reconnect, unlock a current handover Station and start an operator shift. Load current work and capture a new command and photo. Only its successful replay can resolve this failure.`}</p>
        {/* persona-fx-lending-r2 F9: task language. The address carries the station credential, so it is typed here
            for this one use and never stored. */}
        <Field label={t`Handover station address`}
          hint={t`Copy it from the address bar of the handover station, or from the station's link in the staff console. It opens the station with this handover ready to record again.`}>
          <input className="desk-input" type="url" inputMode="url" autoComplete="off" value={stationUrl} onChange={(event) => setStationUrl(event.target.value)} /></Field>
        <button type="button" className="desk-button-primary" disabled={!navigator.onLine || !stationUrl} onClick={openStation}>{t`Open corrective handover`}</button>
      </>}
    </section> : null}
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
  </div>;
}
