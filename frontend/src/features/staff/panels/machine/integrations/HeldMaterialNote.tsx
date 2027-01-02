import { t } from "@lingui/core/macro";

/** Why a held device report waits, and the one way to apply it without billing the material (r3 F6). */
export function HeldMaterialNote({ disabled, onWaive }: { disabled: boolean; onWaive: () => void }) {
  return <div className="flex w-full flex-wrap items-center gap-2">
    <p className="min-w-0 flex-1 text-sm text-muted">{t({ id: "machines.report.materialHeld", message: "The member reported material that nobody has recorded. Record it on the job first so it is charged." })}</p>
    <button type="button" className="desk-button-ghost min-h-11" disabled={disabled} onClick={onWaive}>
      {t({ id: "machines.report.waiveMaterial", message: "Apply without charging for it" })}</button>
  </div>;
}
