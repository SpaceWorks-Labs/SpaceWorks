import { t } from "@lingui/core/macro";
import { useCallback, useRef, useState } from "react";
import { staffRequest } from "../../lib/api";
import type { ContainerPick } from "./panels/SearchPickers";
import type { QrResolveResponse } from "./DirectLoansTypes";

/**
 * The optional handout container, shared by the counter form and the guided handout: the picked
 * id and label, and a scan that only accepts an active container of this space. UX-PRO-FIX-2 R3:
 * the container is found by server search, so no list of every container is loaded here.
 */
export function useDirectLoanContainer(makerspaceId: number) {
  const [containerId, setContainerId] = useState("");
  const [label, setLabel] = useState<string | undefined>();
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState("");
  const choose = useCallback((id: string, container: ContainerPick | null) => { setContainerId(id); setLabel(container?.label); }, []);
  // A scan that answers after `reset` belongs to the handout that was closed.
  const attempt = useRef(0);
  const scan = async (payload: string) => {
    const mine = attempt.current;
    try {
      const result = await staffRequest<QrResolveResponse & { qr?: { makerspace?: number } }>("/admin/qr/resolve", { method: "POST", body: JSON.stringify({ payload }) });
      if (mine !== attempt.current) return;
      const target = result.target;
      if (target.type !== "box") { setScanError(t`Scanned QR is not a container.`); return; }
      const container = result.qr?.makerspace === undefined || result.qr.makerspace === makerspaceId
        ? await staffRequest<ContainerPick>(`/admin/containers/${target.id}`).catch(() => null) : null;
      if (mine !== attempt.current) return;
      if (!container || container.is_active === false) {
        setScanError(t`That container isn't available for handout (inactive or not found).`);
        return;
      }
      choose(String(container.id), container);
      setScanError("");
    } catch {
      if (mine === attempt.current) setScanError(t`Could not resolve the scanned QR.`);
    } finally {
      if (mine === attempt.current) setScanning(false);
    }
  };
  const reset = useCallback(() => { attempt.current += 1; setContainerId(""); setLabel(undefined); setScanning(false); setScanError(""); }, []);
  return {
    containerId, scanning, label: containerId ? label : undefined,
    scan, reset, closeScanner: () => setScanning(false),
    field: { makerspaceId, containerId, onContainerChange: choose, scanError, onScanClick: () => { setScanError(""); setScanning(true); } },
  };
}
