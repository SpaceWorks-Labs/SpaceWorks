import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../../../lib/api";
import { ConfirmDialog } from "../../../../components/ui";
import { Pagination } from "../../../../components/ui/Pagination";
import { usePaginatedQuery } from "../../../../lib/usePaginatedQuery";

type Material = { id: number; name: string; colours: string[]; is_active: boolean };

export function MaterialCataloguePanel({ makerspaceId, typeId, custom, materialsEnabled, intakeEnabled , visible = true }: { visible?: boolean; makerspaceId: number; typeId: number; custom: boolean; materialsEnabled: boolean; intakeEnabled: boolean }) {
  const client = useQueryClient();
  const path = `/admin/makerspaces/${makerspaceId}/machine-materials`;
  const key = ["machine-materials", makerspaceId, typeId];
  const rows = usePaginatedQuery<Material>({ key, path: `${path}?machine_type_id=${typeId}`, enabled: materialsEnabled, resetKey: `${makerspaceId}:${typeId}` });
  const [name, setName] = useState("");
  const [colours, setColours] = useState("");
  const refresh = () => client.invalidateQueries({ queryKey: key });
  const add = useMutation({ mutationFn: () => staffRequest(path, { method: "POST", body: JSON.stringify({ machine_type: typeId, name, colours: colours.split(",").map(v => v.trim()).filter(Boolean) }) }), onSuccess: () => { setName(""); refresh(); } });
  const toggle = useMutation({ mutationFn: (row: Material) => staffRequest(`${path}/${row.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !row.is_active }) }), onSuccess: refresh });
  const intake = useQuery({ queryKey: ["staff-intake", makerspaceId, typeId], queryFn: () => staffRequest<{ intake_schema: unknown }>(`/admin/makerspaces/${makerspaceId}/machine-types/${typeId}/intake`), enabled: custom && intakeEnabled });
  if (!visible) return null;
  return <section className="grid gap-3 rounded border border-line p-3">
    <h3 className="title-section">{t`Material catalogue and job intake`}</h3>
    <p className="text-sm text-muted">{t`Colours belong to each material. Pricing stays in the existing pricing settings.`}</p>
    {rows.data?.results.map(row => <div key={row.id} className="flex flex-wrap items-center justify-between gap-2 text-sm"><span className="min-w-0 break-words">{row.name}: {row.colours.join(", ")}</span><button type="button" className="desk-button-ghost" disabled={toggle.isPending} onClick={() => toggle.mutate(row)}>{row.is_active ? t`Disable` : t`Enable`}</button></div>)}
    {materialsEnabled ? <Pagination page={rows.page} totalPages={rows.totalPages} count={rows.count} pageSize={rows.pageSize} onChange={rows.setPage} /> : null}
    {materialsEnabled ? <form className="grid gap-2" onSubmit={event => { event.preventDefault(); add.mutate(); }}>
      <label className="grid gap-1 text-sm">{t`Material name`}<input className="desk-input" required maxLength={100} value={name} onChange={event => setName(event.target.value)} /></label>
      <label className="grid gap-1 text-sm">{t`Colours, separated by commas`}<input className="desk-input" required value={colours} onChange={event => setColours(event.target.value)} /></label>
      <button className="desk-button" disabled={add.isPending}>{t`Add material`}</button>
    </form> : null}
    {custom && intakeEnabled ? <IntakeSchemaForm key={`${makerspaceId}:${typeId}:${JSON.stringify(intake.data?.intake_schema)}`}
      makerspaceId={makerspaceId} typeId={typeId} saved={intake.isSuccess ? intake.data?.intake_schema : undefined} /> : null}
    {[rows.error, intake.error, add.error, toggle.error].map((error, index) => error ? <p role="alert" className="text-sm text-danger" key={index}>{error.message}</p> : null)}
  </section>;
}

function emptyObject(value: unknown) {
  return value !== null && typeof value === "object" && !Array.isArray(value) && Object.keys(value).length === 0;
}

function IntakeSchemaForm({ makerspaceId, typeId, saved }: { makerspaceId: number; typeId: number; saved: unknown }) {
  const client = useQueryClient();
  const [schema, setSchema] = useState(() => saved === undefined ? "" : JSON.stringify(saved, null, 2));
  const [schemaError, setSchemaError] = useState("");
  const [clearing, setClearing] = useState(false);
  const save = useMutation({
    mutationFn: (parsed: unknown) => staffRequest(`/admin/makerspaces/${makerspaceId}/machine-types/${typeId}/intake`, {
      method: "PUT", body: JSON.stringify({ intake_schema: parsed }),
    }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["staff-intake", makerspaceId, typeId] }),
  });
  return <><form className="grid gap-2" onSubmit={event => { event.preventDefault();
      if (saved === undefined || save.isPending || clearing) return;
      try {
        const parsed: unknown = JSON.parse(schema);
        setSchemaError("");
        if (emptyObject(parsed) && !emptyObject(saved)) {
          save.reset();
          setClearing(true);
        } else save.mutate(parsed);
      } catch { setSchemaError(t`Enter valid JSON.`); } }}>
      <label className="grid gap-1 text-sm">{t`Intake schema`}<textarea className="desk-input min-h-32 code-text" value={schema} disabled={saved === undefined || save.isPending} onChange={event => setSchema(event.target.value)} /></label>
      <p className="text-xs text-muted">{t`Use version 1 with a fields array. Each field has key, label, type (text, number, integer, choice or boolean) and optional required. Choice fields need choices. Numeric fields accept min/max. Empty object disables intake. Enable Structured machine intake in features to show it publicly.`}</p>
      <button className="desk-button justify-self-start" disabled={saved === undefined || save.isPending}>{t`Save intake schema`}</button>
    </form>
    {schemaError || (save.error && !clearing) ? <p role="alert" className="text-sm text-danger">{schemaError || save.error?.message}</p> : null}
    <ConfirmDialog open={clearing} tone="danger" safePrimary title={t`Disable structured intake?`}
      message={t`Saving an empty schema removes all the saved intake fields.`} confirmLabel={t`Disable intake`}
      pending={save.isPending} error={save.error} onCancel={() => setClearing(false)}
      onConfirm={() => save.mutate({}, { onSuccess: () => setClearing(false) })} />
  </>;
}
