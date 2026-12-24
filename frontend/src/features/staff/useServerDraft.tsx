import { t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import { LiveStatus } from "../../components/ui/LiveStatus";
import { keepTyped } from "../../lib/keepTyped";
import { useUnsavedWork } from "../../lib/unsavedWork";

const same = (left: unknown, right: unknown) => JSON.stringify(left) === JSON.stringify(right);

/**
 * screens-01a F4: a settings form whose record can change on the server while someone types (a photo upload next to it
 * writes `updated_at`). When `version` changes, fields the person has not touched take the new server value and typed
 * fields are kept. `changedElsewhere` is true when a typed field was also changed on the server. After this form's
 * own save call the `reseed` of the render that sent it: it knows what was sent, so sent fields take the server's
 * normalised values and text typed while the save ran stays (screens-04 L3).
 */
export function useServerDraft<V extends object>(server: V | undefined, version: string | undefined, empty: V): {
  values: V; setValues: Dispatch<SetStateAction<V>>; changedElsewhere: boolean; reseed: () => void;
} {
  const [values, setValues] = useState<V>(server ?? empty);
  const [conflict, setConflict] = useState(false);
  const baseline = useRef(server);
  useEffect(() => {
    if (!server) return;
    const before = baseline.current;
    baseline.current = server;
    if (!before) { setValues(server); return; }
    if (same(before, server)) return;
    const typed = (Object.keys(values) as (keyof V)[]).filter((key) => !same(values[key], before[key]));
    setValues({ ...server, ...Object.fromEntries(typed.map((key) => [key, values[key]])) });
    if (typed.some((key) => !same(before[key], server[key]) && !same(values[key], server[key]))) setConflict(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- merge once per server revision; `server` is rebuilt on every render
  }, [version]);
  // Discarding (or typing the server's own value) settles the conflict; a later edit starts without the warning.
  useEffect(() => { if (conflict && server && same(values, server)) setConflict(false); }, [conflict, server, values]);
  useUnsavedWork(!same(values, server ?? empty));
  const reseed = () => {
    const latest = baseline.current;
    if (latest) setValues((current) => keepTyped(current, values, latest));
    setConflict(false);
  };
  return { values, setValues, changedElsewhere: conflict && Boolean(server) && !same(values, server), reseed };
}

/** Says that a typed field was also changed by someone else. Not shown while this form's own save is running. */
export function ChangedElsewhereNote({ show }: { show: boolean }) {
  return show ? <LiveStatus className="text-sm text-warn-ink">{t`This changed elsewhere while you were editing. Your text is kept, and saving replaces the other change.`}</LiveStatus> : null;
}
