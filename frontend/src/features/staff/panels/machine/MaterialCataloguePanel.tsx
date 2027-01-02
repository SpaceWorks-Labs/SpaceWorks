import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../../lib/api";
import { Pagination } from "../../../../components/ui/Pagination";
import { usePaginatedQuery } from "../../../../lib/usePaginatedQuery";
import { IntakeFieldsEditor } from "./typeWizard/IntakeFieldsEditor";
import { UnitLimitNote, useUnitLimited } from "../../units/unitLimit";
import { useUnsavedForm, useUnsavedWork } from "../../../../lib/unsavedWork";

type Material = { id: number; name: string; colours: string[]; is_active: boolean };

export function MaterialCataloguePanel({ makerspaceId, typeId, custom, materialsEnabled, intakeEnabled , visible = true }: { visible?: boolean; makerspaceId: number; typeId: number; custom: boolean; materialsEnabled: boolean; intakeEnabled: boolean }) {
  const client = useQueryClient();
  const limited = useUnitLimited(makerspaceId, visible);
  const path = `/admin/makerspaces/${makerspaceId}/machine-materials`;
  const key = ["machine-materials", makerspaceId, typeId];
  const rows = usePaginatedQuery<Material>({ key, path: `${path}?machine_type_id=${typeId}`, enabled: materialsEnabled, resetKey: `${makerspaceId}:${typeId}` });
  const [name, setName] = useState("");
  useUnsavedWork(name !== "");
  const [colours, setColours] = useState("");
  const coloursSent = useUnsavedForm(colours); // they stay after a save, for the next material
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const add = useMutation({ mutationFn: () => staffRequest(path, { method: "POST", body: JSON.stringify({ machine_type: typeId, name, colours: colours.split(",").map(v => v.trim()).filter(Boolean) }) }), onSuccess: () => { setName(""); refresh(); } });
  const toggle = useMutation({ mutationFn: (row: Material) => staffRequest(`${path}/${row.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !row.is_active }) }), onSuccess: refresh });
  if (!visible) return null;
  return <section className="grid gap-3 rounded border border-line p-3">
    <h3 className="title-section">{t`Material catalogue and job intake`}</h3>
    <p className="text-sm text-muted">{t`Colours belong to each material. Pricing stays in the existing pricing settings.`}</p>
    {rows.data?.results.map(row => <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 text-sm"><span className="min-w-0 break-words">{row.name}: {row.colours.join(", ")}</span><button type="button" className="desk-button-ghost" disabled={limited || toggle.isPending} onClick={() => toggle.mutate(row)}>{row.is_active ? t`Disable` : t`Enable`}</button></div>)}
    {materialsEnabled ? <Pagination page={rows.page} totalPages={rows.totalPages} count={rows.count} pageSize={rows.pageSize} onChange={rows.setPage} /> : null}
    {materialsEnabled && limited ? <UnitLimitNote /> : null}
    {materialsEnabled && !limited ? <form className="grid gap-2" onSubmit={event => { event.preventDefault(); add.mutate(undefined, { onSuccess: coloursSent }); }}>
      <label className="grid gap-1 text-sm">{t`Material name`}<input className="desk-input" required maxLength={100} value={name} onChange={event => setName(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Colours, separated by commas`}<input className="desk-input" required value={colours} onChange={event => setColours(event.target.value)} /></label>
      <button className="desk-button" disabled={add.isPending}>{t`Add material`}</button>
    </form> : null}
    {custom && intakeEnabled ? <IntakeFieldsEditor makerspaceId={makerspaceId} typeId={typeId} /> : null}
    {[rows.error, add.error, toggle.error].map((error, index) => error ? <p role="alert" className="text-sm text-danger" key={index}>{error.message}</p> : null)}
  </section>;
}
