import { ph, t } from "@lingui/core/macro";
import { assetStatusLabel } from "./InventoryPanelShared";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { staffRequest } from "../../../lib/api";
import { fieldErrors } from "../../../lib/api/errors";
import { BoxArt } from "../../../components/BoxSpinner";
import { Field, FormErrorSummary } from "../../../components/ui";
import { ContainerSearchPicker } from "./SearchPickers";
import { useUnsavedForm } from "../../../lib/unsavedWork";

type AssetEditRow = {
  id: number;
  asset_tag: string;
  serial_number: string;
  status: string;
  box: number | null;
  notes: string;
  public_self_checkout_enabled: boolean;
};

const LOCKED_STATUSES = ["issued", "reserved"];

export function AssetEditForm({
  asset,
  makerspaceId,
  onSaved,
  onCancel,
}: {
  asset: AssetEditRow;
  makerspaceId: number;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const [assetTag, setAssetTag] = useState(asset.asset_tag);
  const [serial, setSerial] = useState(asset.serial_number);
  const [boxId, setBoxId] = useState(asset.box ? String(asset.box) : "");
  const [notes, setNotes] = useState(asset.notes ?? "");
  const [publicEnabled, setPublicEnabled] = useState(asset.public_self_checkout_enabled);
  useUnsavedForm([assetTag, serial, boxId, notes, publicEnabled]);
  const locked = LOCKED_STATUSES.includes(asset.status);
  const save = useMutation({
    mutationFn: () =>
      staffRequest(`/admin/assets/${asset.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          asset_tag: assetTag.trim(),
          serial_number: serial.trim(),
          box: boxId ? Number(boxId) : null,
          notes: notes.trim(),
          public_self_checkout_enabled: publicEnabled,
        }),
      }),
    onSuccess: onSaved,
  });
  const errors = fieldErrors(save.error);

  if (locked) {
    return (
      <p className="mt-2 text-xs text-warn-ink">
        {t`This asset is currently ${ph({ assetStatus: assetStatusLabel(asset.status) })}; finish its loan before editing its details.`}</p>
    );
  }

  return (
    <form
      className="mt-2 grid gap-2 rounded-md border border-line bg-bg p-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (assetTag.trim()) save.mutate();
      }}
    >
      {/* UX-PRO-FIX-2: refused fields are named under each field, with a focused summary. */}
      <FormErrorSummary error={save.error} fields={{ asset_tag: { id: `asset-${asset.id}-tag`, label: t`Asset tag` },
        serial_number: { id: `asset-${asset.id}-serial`, label: t`Serial number` }, notes: { id: `asset-${asset.id}-notes`, label: t`Notes` } }} />
      <div className="grid gap-2 sm:grid-cols-2">
        <Field label={t`Asset tag`} error={errors.asset_tag}>
          <input id={`asset-${asset.id}-tag`} className="desk-input" value={assetTag} onChange={(e) => setAssetTag(e.target.value)} required />
        </Field>
        <Field label={t`Serial number`} error={errors.serial_number} optional>
          <input id={`asset-${asset.id}-serial`} className="desk-input" value={serial} onChange={(e) => setSerial(e.target.value)} />
        </Field>
      </div>
      {/* UX-PRO-FIX-2 R3: find the container by server search; removing the chip leaves it with no container. */}
      <ContainerSearchPicker makerspaceId={makerspaceId} label={t`Container`} value={boxId} onChange={(id) => setBoxId(id)} />
      {errors.box ? <p className="text-xs text-danger">{errors.box}</p> : null}
      <Field label={t`Notes`} error={errors.notes} optional>
        <textarea id={`asset-${asset.id}-notes`} className="desk-input min-h-16 w-full" value={notes} onChange={(e) => setNotes(e.target.value)} />
      </Field>
      <label className="eyebrow flex items-center gap-2">
        <input type="checkbox" checked={publicEnabled} onChange={(e) => setPublicEnabled(e.target.checked)} />
        <span>{t`Enabled for public self-checkout`}</span>
      </label>
      {save.error && !Object.keys(errors).length ? <p className="text-xs text-danger">{save.error.message}</p> : null}
      <div className="desk-actions flex flex-wrap justify-end gap-2">
        <button className="desk-button-ghost" type="button" disabled={save.isPending} onClick={onCancel}>{t`Cancel`}</button>
        <button className="desk-button-primary" type="submit" disabled={save.isPending || !assetTag.trim()}>
          {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}
        </button>
      </div>
    </form>
  );
}
