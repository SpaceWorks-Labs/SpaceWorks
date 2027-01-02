import { ph, plural, t } from "@lingui/core/macro";
import { machineStatusLabel } from "./machineStatusLabel";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { StatusBadge, Tabs, StatusPill } from "../../../../components/ui";
import { DetailLayout } from "../../../../components/layouts";
import { opsQueryState } from "../../opsPresentation";
import { useMachineStatus } from "./useMachineStatus";
import { getMachine, machineKeys } from "../../machinesApi";
import { ConsumablesTab } from "./ConsumablesTab";
import { DocumentsTab } from "./DocumentsTab";
import { ErrorsTab } from "./ErrorsTab";
import { MaintenanceTab } from "./MaintenanceTab";
import { LockoutBadge } from "./DowntimePanel";
import { OperatorsTab } from "./OperatorsTab";
import { OverviewTab } from "./OverviewTab";
import { UsageTab } from "./UsageTab";
import { WarrantyTab } from "./WarrantyTab";
import { MachineRelatedTab } from "./MachineRelatedTab";
import { MachineGlance } from "./MachineGlance";
import { SessionList } from "./sessions/SessionsScreen";
import { SessionQrCard } from "./sessions/SessionQrCard";
import { MachineAccessPanel } from "../../../machine-access/MachineAccessPanel";
import { OpenToAllToggle } from "../../../machine-access/OpenToAllToggle";
import { MachineRequiredQuiz } from "../../../machine-access/MachineRequiredQuiz";
import { SupervisedMachineTab } from "../../../supervised-sessions/SupervisedMachineTab";
import { TagOutPanel } from "../../../safety/TagOutPanel";

const BASE_TABS = ["Overview", "Operators", "Consumables", "Usage", "Documents", "Errors"] as const;
export type MachineTab = (typeof BASE_TABS)[number] | "Maintenance" | "Warranty" | "Sessions" | "Supervised" | "Safety" | "Access" | "Related";
const JUMP_TABS: readonly MachineTab[] = ["Maintenance", "Consumables", "Sessions", "Warranty"];
/** Tab keys stay stable English ids (deep links use `detail_tab=Maintenance`); the labels are translated. */
const tabLabel = (tab: MachineTab): string => ({
  Overview: t`Overview`, Operators: t`Operators`, Consumables: t`Consumables`, Usage: t`Usage`, Documents: t`Documents`,
  Errors: t`Errors`, Maintenance: t`Maintenance`, Warranty: t`Warranty`, Sessions: t`Sessions`, Supervised: t`Supervised`, Safety: t`Safety`,
  Access: t`Access`, Related: t`Related`,
})[tab];

export function MachineDrawer({
  machineId, makerspaceId, canManageMachines, maintenanceEnabled, onClose, enabledFeatures = [], publicBase = "",
}: {
  machineId: number;
  enabledFeatures?: string[];
  makerspaceId: number;
  canManageMachines: boolean;
  maintenanceEnabled: boolean;
  onClose: () => void;
  /** Member-site path prefix for the session QR (`/m/<slug>`, or "" on a single-space site). */
  publicBase?: string;
}) {
  const [params] = useSearchParams();
  const [chosenTab, setActiveTab] = useState<MachineTab>(params.get("detail_tab") === "Maintenance" && maintenanceEnabled ? "Maintenance" : "Overview");
  const machine = useQuery({
    queryKey: machineKeys.detail(machineId),
    queryFn: () => getMachine(machineId),
  });
  const details = machine.data;
  const retired = details?.is_active === false;
  const changeStatus = useMachineStatus(machineId, makerspaceId, details?.status === "idle" ? "running" : "idle");
  const maintenanceAllowed = maintenanceEnabled && details?.can_operate === true;
  const mainRef = useRef<HTMLDivElement>(null);
  // A tab tapped at the edge of the phone's scrolling tab row is brought fully into view
  // (iOS Safari does not focus a tapped button, so focus alone never scrolls it there).
  useEffect(() => {
    mainRef.current?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [chosenTab]);
  const tabs: readonly MachineTab[] = [
    ...BASE_TABS.slice(0, 4),
    ...(maintenanceAllowed ? ["Maintenance" as const] : []),
    ...BASE_TABS.slice(4),
    // The machines parent's own warranty switch (#97, C-9).
    ...(details?.can_edit && enabledFeatures.includes("machines.warranty") ? ["Warranty" as const] : []),
    // Machine sessions (L23): this machine's live and finished sessions.
    ...(canManageMachines && enabledFeatures.includes("machines.sessions") ? ["Sessions" as const] : []),
    // Decision 223 (d): supervised workshop sessions; operators instruct, managers oversee.
    ...((canManageMachines || details?.can_operate) && enabledFeatures.includes("machines.supervised_sessions") ? ["Supervised" as const] : []),
    // Lockout/tag-out (safety.tagout): operators tag out, managers sign off.
    ...((canManageMachines || details?.can_operate) && enabledFeatures.includes("safety.tagout") ? ["Safety" as const] : []),
    // Decision 319: who may use this machine (granted by the space manager), and the open-to-all switch.
    ...(canManageMachines ? ["Access" as const] : []),
    // MC11: jobs, incidents and links into every other area that touches this machine.
    "Related" as const,
  ];
  // A link may name a tab this person is not offered (or that a switch took away): show Overview, never an empty panel.
  const activeTab: MachineTab = tabs.includes(chosenTab) ? chosenTab : "Overview";

  return <DetailLayout presentation="drawer" open onClose={onClose} drawerWidth={720}
    title={details?.name ?? t`Machine details`} state={opsQueryState(machine, "machine")}
    identity={details?.image_url ? { kind: "image", src: details.image_url } : { kind: "icon", icon: "Cog", tone: "accent" }}
    status={details ? <><StatusBadge status={details.status} label={machineStatusLabel(details.status)} />{!details.is_active ? <StatusPill label={t`Retired`} tone="warn" /> : null}{maintenanceAllowed ? <LockoutBadge machineId={machineId} /> : null}</> : undefined}
    // UX-B: the quick toggle is only idle <-> running; a machine in maintenance or offline leaves that state through its own flow.
    actions={{ primary: details?.can_operate && !retired && ["idle", "running"].includes(details.status) ? { label: details.status === "idle" ? t`Mark running` : t`Mark idle`, pending: changeStatus.isPending, onClick: () => changeStatus.mutate() } : undefined }}
    meta={details ? [details.machine_type.name, plural(ph({ usageHours: Number(details.usage_hours) }), { one: "# total hour", other: "# total hours" })] : undefined}
    /* Phones keep the shared tab bar's single scrolling row (eight tabs wrapped into three ragged
       rows there); from `sm` the drawer is wide enough that every tab fits once wrapped, so the
       row wraps instead of hiding tabs behind a scroll. */
    main={details ? <div ref={mainRef} className="grid min-w-0 gap-6 sm:[&_[role=tablist]]:flex-wrap sm:[&_[role=tablist]]:overflow-visible sm:[&_[role=tablist]]:[mask-image:none]">
      {changeStatus.error ? <p role="alert" className="text-sm text-danger">{changeStatus.error.message}</p> : null}
      <Tabs label={t`Machine details`} tabs={tabs.map(tab => ({ key: tab, label: tabLabel(tab), href: "#" }))} activeKey={activeTab} onChange={key => setActiveTab(key as MachineTab)}>
            {activeTab === "Overview" ? <div className="grid gap-6">
              <MachineGlance machine={details} makerspaceId={makerspaceId} tabs={tabs} onJump={setActiveTab}
                maintenanceAllowed={maintenanceAllowed} sessionsShown={tabs.includes("Sessions")} />
              <OverviewTab
                publicDetailsEnabled={enabledFeatures.includes("machines.public_detail")}
                machine={details}
                makerspaceId={makerspaceId}
                canManageMachines={canManageMachines}
                canEdit={details.can_edit}
                canOperate={details.can_operate}
                canRetire={details.can_retire}
                canUnretire={details.can_unretire}
              />
            </div> : null}
            {activeTab === "Access" ? <div className="grid gap-4">
              <OpenToAllToggle machineId={machineId} makerspaceId={makerspaceId} value={details.open_to_all_members === true} canEdit={details.can_manage === true} unitLocked={details.access_whole_space_only === true} />
              {details.can_manage === true && !retired ? <MachineRequiredQuiz key={machineId} machineId={machineId} unitLocked={details.access_whole_space_only === true} /> : null}
              <MachineAccessPanel makerspaceId={makerspaceId} machineId={machineId} targets={{ machines: [], types: [] }} />
            </div> : null}
            {retired && ["Operators", "Consumables", "Usage", "Documents", "Errors"].includes(activeTab) ? (
              <p className="text-sm text-muted">{t`Reactivate this machine on the Overview tab to make changes.`}</p>
            ) : null}
            {activeTab === "Operators" ? (
              <OperatorsTab key={String(retired)} machineId={machineId} canDelegate={!retired && details.can_delegate} />
            ) : null}
            {activeTab === "Consumables" ? (
              <ConsumablesTab key={String(retired)} machineId={machineId} canEdit={!retired && details.can_edit}
                canOperate={!retired && details.can_operate} />
            ) : null}
            {activeTab === "Usage" ? (
              <UsageTab key={String(retired)} machineId={machineId} makerspaceId={makerspaceId} canOperate={!retired && details.can_operate} />
            ) : null}
            {activeTab === "Maintenance" && maintenanceAllowed ? (
              <MaintenanceTab
                metersEnabled={enabledFeatures.includes("maintenance.meters")}
                feedEnabled={enabledFeatures.includes("maintenance.calendar_feed")}
                makerspaceId={makerspaceId}
                machineId={machineId}
                canEdit={details.can_edit}
                canOperate={details.can_operate}
                enabled={activeTab === "Maintenance" && maintenanceAllowed}
                retired={!details.is_active}
              />
            ) : null}
            {activeTab === "Documents" ? (
              <DocumentsTab key={String(retired)} machineId={machineId} canEdit={!retired && details.can_edit} />
            ) : null}
            {activeTab === "Errors" ? (
              <ErrorsTab key={String(retired)} machineId={machineId} canOperate={!retired && details.can_operate} />
            ) : null}
            {activeTab === "Sessions" ? <div className="grid gap-4">
              <SessionQrCard machineId={machineId} machineName={details.name} basePath={publicBase} />
              {(["live", "review", "closed"] as const).map(status => <section key={status} className="grid gap-2" aria-labelledby={`machine-sessions-${status}`}>
                <h3 id={`machine-sessions-${status}`} className="title-section">{status === "live" ? t`Live` : status === "review" ? t`To check` : t`Closed`}</h3>
                <SessionList makerspaceId={makerspaceId} machineId={machineId} status={status} /></section>)}
            </div> : null}
            {activeTab === "Warranty" && details.can_edit ? (
              <WarrantyTab machineId={machineId} />
            ) : null}
            {activeTab === "Related" ? <MachineRelatedTab machine={details} makerspaceId={makerspaceId} canManageMachines={canManageMachines}
              jumps={JUMP_TABS.filter(tab => tabs.includes(tab)).map(tab => ({ key: tab, label: tabLabel(tab) }))} onJump={key => setActiveTab(key as MachineTab)} /> : null}
            {activeTab === "Safety" && tabs.includes("Safety") ? <TagOutPanel makerspaceId={makerspaceId} machineId={machineId} /> : null}
            {activeTab === "Supervised" && tabs.includes("Supervised") ? <SupervisedMachineTab makerspaceId={makerspaceId} machineId={machineId} /> : null}</Tabs>
    </div> : null} />;
}
