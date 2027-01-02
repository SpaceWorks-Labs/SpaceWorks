import { ph, t } from "@lingui/core/macro";
import { assetStatusLabel } from "../staff/panels/InventoryPanelShared";
import { useMutation } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useStatusAnnouncement } from "../../components/ui/EmptyState";
import { KioskLayout } from "../../components/layouts";
import { Card, EmptyState, KeyValueCard, ScanWorkbench, StatusPill } from "../../components/ui";
import { RouteLink } from "../../components/ui/RouteLink";
import { ThemeToggle } from "../../components/ThemeToggle";
import { staffRequest } from "../../lib/api";
import { currentSessionContext } from "../../lib/api/sessionContext";
import { useStationConnection } from "./useStationConnection";
import { isRetryable } from "../../lib/api/errors";
import { persistSelectedMakerspace } from "../staff/staffTabs";
import { scannerConsoleLinks, type ScannedLabel } from "./scannerConsoleLinks";

type ResolveResult = ScannedLabel & { qr?: { makerspace: number; makerspace_id?: number } };
const words = (value: string) => value.replace(/_/g, " ").replace(/^./, letter => letter.toUpperCase());
const targetTypeLabel = (type: string) => type === "box" ? t`Box` : type === "asset" ? t`Asset` : type === "product" ? t`Item` : type === "member_card" ? t`Member card` : words(type);
const fieldLabel = (key: string) => ({ name: t`Name`, label: t`Label`, code: t`Code`, asset_tag: t`Asset tag`,
  product: t`Item`, status: t`Status` } as Record<string, string>)[key] ?? words(key);

export function ScannerPage() {
  const online = useStationConnection();
  const context = currentSessionContext();
  const resolving = useRef(false);
  const [scanNotice, setScanNotice] = useState("");
  const noticeRole = useStatusAnnouncement(scanNotice || undefined);
  const resolve = useMutation({ mutationFn: (payload: string) => {
    return staffRequest<ResolveResult>("/admin/qr/resolve", {
      method: "POST", body: JSON.stringify({ payload: payload.trim() }),
    }, context);
  }, onSettled: () => { resolving.current = false; } });
  function resolveLabel(payload: string) {
    if (resolving.current) { setScanNotice(t`A scan is still being checked. Scan this label again when it finishes.`); return; }
    setScanNotice("");
    resolving.current = true;
    resolve.mutate(payload);
  }
  const target = resolve.data?.target;
  const links = resolve.data ? scannerConsoleLinks(resolve.data) : [];
  // A scan finds labels in any space this person works in, so the console must open the label's own space.
  const spaceId = resolve.data?.qr?.makerspace_id ?? resolve.data?.qr?.makerspace;
  const title = target ? String(target.name ?? target.label ?? target.product ?? t`Label resolved`) : t`Scan a label`;
  return <KioskLayout context={{ title: t`Scanner`, subtitle: t`Scan a label or paste its code.` }} connection={{ online }}
    mode="work" headerActions={[]} state={{ status: "ready" }}
    work={{ capture: <ScanWorkbench searchLabel={t`QR payload`} helper={t`Scan or paste QR payload. Only labels your staff role in this makerspace can see are resolved.`}
      onFind={resolveLabel} onScan={resolveLabel} findPending={resolve.isPending}
      result={resolve.isError ? { tone: "danger", title: t`Couldn't resolve this label`, summary: resolve.error.message,
        // Decision 588: a refused label (403/404) is resolved the same way again, so it offers the next scan instead.
        next: isRetryable(resolve.error) ? { label: t`Try again`, onClick: () => { if (resolve.variables) resolveLabel(resolve.variables); } }
          : { label: t`Next scan`, onClick: () => resolve.reset() } } : target ? {
          tone: "success", title, summary: t`${ph({ targetTypeLabel: targetTypeLabel(String(target.type ?? "product")) })} · Label resolved`,
          next: { label: t`Next scan`, onClick: () => resolve.reset() },
        } : undefined} />,
      panel: <div className="grid gap-5">{scanNotice ? <p role={noticeRole} className="text-sm text-muted">{scanNotice}</p> : null}{target ? <>
        <KeyValueCard title={t`Resolved label`} items={Object.entries(target).filter(([key]) => key !== "type" && key !== "id" && key !== "product_id").map(([key, value]) => ({ label: fieldLabel(key), value: key === "status" ? <StatusPill label={assetStatusLabel(String(value))} tone={value === "issued" || value === "out" ? "accent" : value === "available" ? "success" : "neutral"} /> : String(value) }))} />
        <Card><h2 className="title-panel">{t`Available actions`}</h2>
          {links.length ? <><p className="mt-2 text-sm text-muted">{t`These open the staff console, where your account may do them.`}</p>
            <div className="mt-4 flex flex-wrap gap-2">{links.map(link => <RouteLink key={link.action} className="desk-button" href={link.href}
              onClick={() => { if (spaceId) persistSelectedMakerspace(spaceId, context); }}>{link.label}</RouteLink>)}</div></>
            : <p className="mt-3 text-sm text-muted">{t`No actions are available for this label.`}</p>}
        </Card>
      </> : <EmptyState message={t`Scan a label or paste its code. Its details will appear here.`} />}
      <ThemeToggle /></div> }} />;
}
