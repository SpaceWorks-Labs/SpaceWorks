import { t } from "@lingui/core/macro";
import { screenshotExtensions, screenshotFormatError } from "../machine-jobs/JobFilesStep";
import type { Dispatch, FormEvent, SetStateAction } from "react";
import type { UseQueryResult } from "@tanstack/react-query";

import { Card, EmptyState, Field } from "../../components/ui";
import { placeFieldErrors } from "../../lib/api/errors";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText } from "../../lib/typedNumber";
import { FilePicker } from "./PublicPrintRequestParts";
import type { TypeIntake } from "../inventory/MachineIntakeForm";
import type { PublicFilamentPool } from "./publicApi";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";

export type FormState = {
  title: string;
  projectBrief: string;
  preferredSettings: string;
  consumablePoolId: string;
  estimatedFilamentGrams: string;
  material: string;
  color: string;
  /** The quantity box's text (line-web-04b-r5): read by `printQuantity`, never turned into 1 when empty. */
  quantity: string;
  sourceLink: string;
};

export const initialForm: FormState = {
  title: "",
  projectBrief: "",
  preferredSettings: "",
  consumablePoolId: "",
  estimatedFilamentGrams: "",
  material: "",
  color: "",
  quantity: "1",
  sourceLink: "",
};

/** The typed quantity as a whole number of 1 or more, with the message to show at the box when it is not one. */
export const printQuantity = (form: FormState) => parseIntegerDraft(form.quantity, 1);

export function optional(value: string) {
  const trimmed = value.trim();
  return trimmed || undefined;
}

// Group active spools by material so same-material filaments are listed together and
// distinguished by color (the public /spools endpoint already orders by material,color).
export function groupPoolsByMaterial(
  pools: PublicFilamentPool[],
): [string, PublicFilamentPool[]][] {
  const groups = new Map<string, PublicFilamentPool[]>();
  for (const pool of pools) {
    const key = pool.material || "Other";
    const bucket = groups.get(key);
    if (bucket) bucket.push(pool);
    else groups.set(key, [pool]);
  }
  return [...groups.entries()];
}

type PrintDetailsFormProps = {
  form: FormState;
  updateField: <K extends keyof FormState>(key: K, value: FormState[K]) => void;
  catalogue?: TypeIntake;
  poolsQuery: UseQueryResult<PublicFilamentPool[], Error>;
  modelFiles: File[];
  setModelFiles: Dispatch<SetStateAction<File[]>>;
  screenshotFiles: File[];
  setScreenshotFiles: Dispatch<SetStateAction<File[]>>;
  submitPending: boolean;
  submitError?: Error | null;
  uploadProgress: string;
  website: string;
  onWebsiteChange: (value: string) => void;
  onSubmit: (event: FormEvent<HTMLFormElement>) => void;
};

export function PrintDetailsForm({
  form,
  updateField,
  poolsQuery,
  catalogue,
  modelFiles,
  setModelFiles,
  screenshotFiles,
  setScreenshotFiles,
  submitPending,
  submitError,
  uploadProgress,
  website,
  onWebsiteChange,
  onSubmit,
}: PrintDetailsFormProps) {
  const noAvailablePools = poolsQuery.isSuccess && (poolsQuery.data?.length ?? 0) === 0;
  // line-web-04b-r5: an emptied or unreadable quantity is named at the box and stops the request; it never becomes 1.
  const quantity = printQuantity(form);
  const errors = placeFieldErrors(submitError, [
    "title", "project_brief", "preferred_settings", "quantity", "estimated_filament_grams", "source_link", "file_ids",
    ...(catalogue?.materials.length ? ["material", "color"] : []),
    ...(noAvailablePools ? [] : ["consumable_pool_id"]),
  ]);
  return (
    <Card>
      <h2 className="title-panel text-brand-ink">
        {t`Print details`}</h2>
      <form className="mt-4 space-y-4" onSubmit={onSubmit}>
        {/* Honeypot: hidden from humans; bots that autofill it trigger the server decoy. */}
        <input
          aria-hidden="true"
          autoComplete="off"
          className="hidden"
          name="website"
          tabIndex={-1}
          value={website}
          onChange={(event) => onWebsiteChange(event.target.value)}
        />
        <fieldset className="space-y-4" disabled={submitPending}><legend className="title-section mb-4">{t`Your print`}</legend>
          <Field label={t`Title`} error={errors.on("title")}>
            <input className="desk-input w-full" required value={form.title} onChange={event => updateField("title", event.target.value)} />
          </Field>
          <Field label={t`Project brief`} error={errors.on("project_brief")}>
            <textarea className="desk-input min-h-24 w-full" value={form.projectBrief} onChange={event => updateField("projectBrief", event.target.value)} />
          </Field>
          <Field label={t`Slicer settings / personal preferences`} error={errors.on("preferred_settings")}>
            <textarea className="desk-input min-h-24 w-full" value={form.preferredSettings} onChange={event => updateField("preferredSettings", event.target.value)} />
          </Field>
        </fieldset>
        <fieldset className="space-y-4" disabled={submitPending}><legend className="title-section mb-4">{t`Material`}</legend>
          {catalogue?.materials.length ? <div className="grid gap-3 md:grid-cols-2">
            <Field label={t`Material`} error={errors.on("material")}><select className="desk-input w-full" value={form.material} onChange={event => { updateField("material", event.target.value); updateField("color", ""); updateField("consumablePoolId", ""); }}><option value="">{t`No preference`}</option>{catalogue.materials.map(material => <option key={material.name}>{material.name}</option>)}</select></Field>
            <Field label={t`Colour`} error={errors.on("color")}><select className="desk-input w-full" value={form.color} required={Boolean(form.material)} onChange={event => updateField("color", event.target.value)}><option value="">{t`Choose a colour`}</option>{catalogue.materials.find(m => m.name === form.material)?.colours.map(c => <option key={c}>{c}</option>)}</select></Field>
          </div> : null}
          <div className="grid gap-4 md:grid-cols-2">
            {noAvailablePools ? (
              <div>
                <span className="mb-1 block text-sm font-semibold text-ink">{t`Filament / material`}</span>
                <EmptyState
                  title={t`No filament currently available`}
                  description={t`There is no filament available to choose right now. You can still submit without a preference, and staff will confirm the options.`}
                />
              </div>
            ) : (
              <div>
                <Field label={t`Filament / material`} error={errors.on("consumable_pool_id")}>
                  <select
                    className="desk-input w-full"
                    value={form.consumablePoolId}
                    onChange={(event) => {
                      updateField("consumablePoolId", event.target.value);
                      const pool = poolsQuery.data?.find(row => String(row.id) === event.target.value);
                      if (pool) { updateField("material", pool.material); updateField("color", pool.color); }
                    }}
                  >
                    <option value="">{t`No preference`}</option>
                    {groupPoolsByMaterial(poolsQuery.data ?? []).map(([material, pools]) => (
                      <optgroup key={material} label={material}>
                        {pools.map((pool) => (
                          <option key={pool.id} value={pool.id}>
                            {pool.color || t`Default color`}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                </Field>
                {poolsQuery.isLoading ? (
                  <LogoLoader label={t`Loading filament…`} size={48} className="min-h-16 py-3" />
                ) : null}
                {poolsQuery.isError ? (
                  <p className="mt-1 text-sm text-danger">
                    {poolsQuery.error.message}
                  </p>
                ) : null}
              </div>
            )}
            <Field label={t`Quantity`} error={quantity.error ?? errors.on("quantity")}>
              <input
                className="desk-input w-full tabular-nums"
                min={1}
                required
                type="number"
                value={form.quantity.replace("\u0000", "")}
                onChange={(event) => updateField("quantity", boxText(event.target))}
              />
            </Field>
            <Field label={t`Estimated filament (g) — optional`} error={errors.on("estimated_filament_grams")}
              hint={t`If you know it from your slicer — staff can adjust this.`}>
              <input
                className="desk-input w-full tabular-nums"
                min={0}
                step="0.01"
                type="number"
                value={form.estimatedFilamentGrams}
                onChange={(event) =>
                  updateField("estimatedFilamentGrams", event.target.value)
                }
              />
            </Field>
            <Field label={t`Source link (optional)`} error={errors.on("source_link")}>
              <input className="desk-input w-full" value={form.sourceLink} onChange={event => updateField("sourceLink", event.target.value)} />
            </Field>
          </div>
        </fieldset>
        <fieldset className="space-y-4" disabled={submitPending} aria-describedby={errors.on("file_ids") ? "print-files-error" : undefined}>
          <legend className="title-section mb-4">{t`Files`}</legend>
          {errors.on("file_ids") ? <p id="print-files-error" className="text-sm text-danger">{errors.on("file_ids")}</p> : null}
          <div className="grid gap-4 md:grid-cols-2">
            <FilePicker
              accept=".stl,.3mf,.step,.stp,.obj,.amf,.ply,.gcode,.gco,.iges,.igs,.dxf"
              files={modelFiles}
              label={t`Model, CAD, or toolpath files`}
              setFiles={setModelFiles}
            />
            <FilePicker
              accept={screenshotExtensions.join(",")}
              validate={screenshotFormatError}
              files={screenshotFiles}
              label={t`Estimated print-time screenshots (Bambu Lab)`}
              setFiles={setScreenshotFiles}
            />
          </div>
        </fieldset>

        {uploadProgress ? <p className="text-sm text-muted">{uploadProgress}</p> : null}
        {errors.general ? (
          <p role="alert" className="rounded-lg border border-danger-line bg-panel px-3 py-2 text-sm text-danger">
            {errors.general}
          </p>
        ) : null}
        <button
          className="desk-button-brand w-full disabled:cursor-not-allowed"
          disabled={
            !form.title.trim() ||
            quantity.value === null ||
            submitPending
          }
          type="submit"
        >
          {submitPending ? <><BoxArt size={16} mono />{t`Sending…`}</> : t`Send print request`}
        </button>
      </form>
    </Card>
  );
}
