import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { ConfirmDialog, Modal } from "../../../../../components/ui";
import type { MachineType } from "../../../machinesApi";
import { WholeSpaceFieldset } from "../../../units/unitLimit";
import { ConsumableProfileEditor } from "./ConsumableProfileEditor";
import { StepAccess } from "./StepAccess";
import { StepBookings } from "./StepBookings";
import { StepDocuments } from "./StepDocuments";
import { StepBasics } from "./StepBasics";
import { StepMachines } from "./StepMachines";
import { StepMaintenance } from "./StepMaintenance";
import { StepNotifications } from "./StepNotifications";
import { StepPricing } from "./StepPricing";
import { StepSafety } from "./StepSafety";
import { BLANK, StepTemplate } from "./StepTemplate";
import { StepIntake } from "./StepsNotes";
import { useApplyTemplate, type ApplyResult, type TypeTemplate } from "./templatesApi";
import { UnsavedStepProvider, useUnsavedSteps } from "./unsavedStep";
import { WIZARD_STEPS, stepLabels, type WizardContext, type WizardStep } from "./wizardTypes";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";

type Props = {
  makerspaceId: number; machineType?: MachineType | null; onClose: () => void; enabledFeatures?: string[];
  machineServiceEnabled?: boolean; printerAdapter?: boolean; hrefFor?: (tab: string) => string;
};

/** "Add a machine type": a step-by-step setup for any machine. Opened on an existing type it is the same editor, every step editable later. */
export function MachineTypeWizard({ makerspaceId, machineType: existing = null, onClose, enabledFeatures = [], machineServiceEnabled = false, printerAdapter = false, hrefFor = () => "#" }: Props) {
  const [type, setType] = useState<MachineType | null>(existing);
  const [step, setStep] = useState<WizardStep>(existing ? "basics" : "template");
  const [template, setTemplate] = useState<TypeTemplate | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [applied, setApplied] = useState<ApplyResult | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [publicMachines, setPublicMachines] = useState(false);
  const { unsaved, report } = useUnsavedSteps();
  // Leaving a step unmounts it, and its typed values with it, so every way out asks first (screens-02b F2b).
  const [leaving, setLeaving] = useState<{ to: WizardStep | "close" } | null>(null);
  const go = (to: WizardStep | "close") => { if (to === "close") onClose(); else setStep(to); };
  const leave = (to: WizardStep | "close") => { if (unsaved) setLeaving({ to }); else go(to); };
  const discardText = t`This step has changes that are not saved. Go back and save them, or discard them.`;
  const apply = useApplyTemplate(makerspaceId);
  const labels = stepLabels();
  const index = WIZARD_STEPS.indexOf(step);
  const reachable = (key: WizardStep) => key === "template" || (key === "basics" ? picked !== null || type !== null : type !== null);
  const ctx: WizardContext = { makerspaceId, machineType: type, spec: template?.spec ?? null, prefill: applied?.prefill ?? null, enabledFeatures, machineServiceEnabled,
    printerAdapter, hrefFor, publicMachines };
  const pick = (row: TypeTemplate | null) => { setPicked(row?.key ?? BLANK); setTemplate(row); setPublicMachines(row?.spec.basics.is_public ?? false); };
  const applyToExisting = () => { if (type && template) apply.mutate({ key: template.key, body: { machine_type_id: type.id } }, { onSuccess: setApplied }); };
  const next = WIZARD_STEPS[index + 1];
  const blocked = !next || !reachable(next);
  const body = {
    template: <><StepTemplate makerspaceId={makerspaceId} selected={picked} onSelect={pick} existing={type !== null} applying={apply.isPending} error={apply.error?.message} />
      {type ? <WholeSpaceFieldset makerspaceId={makerspaceId}><div className="mt-3 grid gap-2"><div><button type="button" className="desk-button-primary min-h-11" disabled={!template || apply.isPending} onClick={applyToExisting}>
        {apply.isPending ? <><BoxArt size={16} mono />{t`Applying…`}</> : t`Apply template to this type`}</button></div>
      {applied ? <LiveStatus className="text-sm text-success-ink">{t`Added ${ph({ consumablesAddedCount: applied.consumables_added.length })}, kept ${ph({ consumablesSkippedCount: applied.consumables_skipped.length })} that already existed.`}</LiveStatus> : null}</div></WholeSpaceFieldset> : null}</>,
    basics: <WholeSpaceFieldset makerspaceId={makerspaceId}><StepBasics key={type?.id ?? "new"} makerspaceId={makerspaceId} machineType={type} template={template} machineServiceEnabled={machineServiceEnabled}
      publicMachines={publicMachines} onPublicChange={setPublicMachines}
      onSaved={(saved, result, note) => { setType(saved); if (result) setApplied(result); setWarning(note); if (!type) setStep("consumables"); }} /></WholeSpaceFieldset>,
    consumables: type ? <WholeSpaceFieldset makerspaceId={makerspaceId}><ConsumableProfileEditor makerspaceId={makerspaceId} typeId={type.id} /></WholeSpaceFieldset> : null,
    intake: <StepIntake ctx={ctx} />, pricing: <StepPricing ctx={ctx} />, access: <StepAccess ctx={ctx} />, bookings: <StepBookings ctx={ctx} />,
    safety: <StepSafety ctx={ctx} />, maintenance: <StepMaintenance ctx={ctx} />, notifications: <StepNotifications ctx={ctx} />,
    documents: <StepDocuments ctx={ctx} />, machines: type ? <StepMachines ctx={ctx} /> : null,
  } satisfies Record<WizardStep, React.ReactNode>;
  return <UnsavedStepProvider report={report}><Modal open size="xl" title={type ? t`Set up ${ph({ typeName: type.name })}` : t`Add a machine type`} onClose={onClose} guardTyping={false} confirmDiscard={unsaved ? discardText : undefined}
    footer={<div className="flex w-full flex-wrap justify-between gap-2">
      <button type="button" className="desk-button-ghost min-h-11" disabled={index === 0} onClick={() => leave(WIZARD_STEPS[index - 1])}>{t`Back`}</button>
      <span className="flex gap-2"><button type="button" className="desk-button-ghost min-h-11" onClick={() => leave("close")}>{t`Close`}</button>
        {next ? <button type="button" className="desk-button-primary min-h-11" disabled={blocked} onClick={() => leave(next)}>{t`Next: ${ph({ label: labels[next] })}`}</button> : <button type="button" className="desk-button-primary min-h-11" onClick={() => leave("close")}>{t`Done`}</button>}</span></div>}>
    <div className="grid gap-4">
      <div className="grid gap-2">
        <p className="eyebrow" aria-live="polite">{t`Step ${ph({ number: index + 1 })} of ${ph({ wizardStepsCount: WIZARD_STEPS.length })}`}</p>
        <progress className="h-2 w-full" max={WIZARD_STEPS.length} value={index + 1} aria-hidden="true" />
        <label className="grid gap-1 text-sm">{t`Go to step`}<select className="desk-input" value={step} onChange={event => leave(event.target.value as WizardStep)}>
          {WIZARD_STEPS.map((key, position) => <option key={key} value={key} disabled={!reachable(key)}>{`${position + 1}. ${labels[key]}`}</option>)}</select></label>
      </div>
      <h3 className="title-panel">{labels[step]}</h3>
      {warning ? <LiveStatus className="rounded-md border border-line bg-surface p-3 text-sm">{t`The type was created, but its job defaults could not be saved: ${warning}. Set them in the Job and intake step.`}</LiveStatus> : null}
      {body[step]}
    </div>
  </Modal>
    <ConfirmDialog open={leaving !== null} tone="danger" safePrimary title={t`Discard changes?`} message={discardText}
      confirmLabel={t`Discard`} cancelLabel={t`Keep editing`} onCancel={() => setLeaving(null)}
      onConfirm={() => { if (leaving) go(leaving.to); setLeaving(null); }} />
  </UnsavedStepProvider>;
}
