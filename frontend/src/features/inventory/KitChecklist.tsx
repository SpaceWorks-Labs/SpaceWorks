import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { staffRequest, tenantPublicRequest } from "../../lib/api";
import { accountStatusRefusal } from "../../lib/api/errors";
import { Field } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { CommitNumberBox } from "../../components/ui/CommitNumber";
import { NumberTextInput } from "../../components/ui/NumberTextInput";
import { parseIntegerDraft } from "../../lib/integerDraft";

/** The counted pieces, or null while the box is empty, unreadable or out of range (line-web-04b r6). */
const counted = (text: string | undefined, most: number) => parseIntegerDraft(text ?? "", 0, most).value;

export type KitComponent = { key: string; label: string; quantity: number };
/** `per_unit` and `item_id` (null for the box) come only with a kiosk return, to recount the kit for a part return. */
export type KitExpectation = KitComponent & { owner_label: string; issue_present?: number; per_unit?: number; item_id?: number | null };
export type KitCount = { key: string; present: number };
export type KitPreview = { components: KitExpectation[] };

export function useKitChecklist(path: string, body: object, enabled = true,
  requestPreview: (path: string, body: object) => Promise<KitPreview> = staffPreview) {
  const token = path + JSON.stringify(body);
  const [capture, setCapture] = useState<{ token: string; values: Record<string, string> }>({ token: "", values: {} });
  useEffect(() => {
    setCapture({ token, values: {} });
  }, [token, enabled]);
  const query = useQuery({
    queryKey: ["kit-checklist-preview", path, token], enabled,
    queryFn: () => requestPreview(path, body), staleTime: 0,
  });
  const components = enabled ? query.data?.components ?? [] : [];
  const values = capture.token === token ? capture.values : {};
  const valid = components.every((row) => counted(values[row.key], row.quantity) !== null);
  return {
    components, values, counts: components.map((row) => ({ key: row.key, present: counted(values[row.key], row.quantity) ?? Number.NaN })),
    ready: !enabled || (query.isSuccess && !query.isFetching && valid),
    loading: enabled && query.isFetching, error: enabled ? query.error?.message : undefined,
    update: (key: string, value: string) => setCapture((current) => ({
      token, values: { ...(current.token === token ? current.values : {}), [key]: value },
    })),
  };
}

export async function toolChecklistRequest(slug: string, body: object, returning: boolean, preview: () => Promise<KitPreview>) {
  try {
    return await preview();
  } catch (error) {
    if (!returning || accountStatusRefusal(error) !== "restricted") throw error;
    return tenantPublicRequest<KitPreview>(slug, `/public/${encodeURIComponent(slug)}/tools/return?checklist=true`, {
      method: "POST", body: JSON.stringify(body),
    });
  }
}

function staffPreview(path: string, body: object) {
  return staffRequest<KitPreview>(path, { method: "POST", body: JSON.stringify(body) });
}

export function useSuppliedKitChecklist(components: KitExpectation[], token: string) {
  const [capture, setCapture] = useState<{ token: string; values: Record<string, string> }>({ token: "", values: {} });
  useEffect(() => { setCapture({ token, values: {} }); }, [token]);
  const values = capture.token === token ? capture.values : {};
  return { components, values, loading: false, error: undefined,
    ready: components.every((row) => counted(values[row.key], row.quantity) !== null),
    counts: components.map((row) => ({ key: row.key, present: counted(values[row.key], row.quantity) ?? Number.NaN })),
    update: (key: string, value: string) => setCapture((current) => ({
      token, values: { ...(current.token === token ? current.values : {}), [key]: value },
    })),
  };
}

export function KitChecklistCapture({ checklist }: { checklist: Pick<ReturnType<typeof useKitChecklist>, "components" | "values" | "loading" | "error" | "update"> }) {
  return <div className="grid gap-2">
    {checklist.loading ? <LogoLoader label={t`Loading kit checklist…`} size={48} className="min-h-16 py-3" /> : null}
    {checklist.error ? <p role="alert" className="text-sm text-danger">{checklist.error}</p> : null}
    {checklist.components.length ? <fieldset className="grid gap-4 rounded-xl border border-line bg-panel p-4">
      <legend className="text-sm font-medium text-ink">{t`Kit component counts`}</legend>
      <p className="text-sm text-muted">{t`Count what is physically present. Enter 0 for a missing component.`}</p>
      {checklist.components.map((row) => <Field key={row.key}
        label={row.issue_present !== undefined
          ? t`${ph({ ownerLabel: row.owner_label })}: ${ph({ label: row.label })} (${ph({ quantity: row.quantity })} expected, ${ph({ issuePresent: row.issue_present })} at issue)`
          : t`${ph({ ownerLabel: row.owner_label })}: ${ph({ label: row.label })} (${ph({ quantity: row.quantity })} expected)`}>
        <NumberTextInput required min="0" max={row.quantity} step="1"
          value={checklist.values[row.key] ?? ""} onChange={(text) => checklist.update(row.key, text)} />
      </Field>)}
    </fieldset> : null}
  </div>;
}

export function KitDefinitionEditor({ value, onChange }: { value: KitComponent[]; onChange: (value: KitComponent[]) => void }) {
  return <fieldset className="grid gap-2 rounded-md border border-line p-3">
    <legend className="text-sm font-medium text-ink">{t`Kit components`}</legend>
    {value.map((row) => <div key={row.key} className="grid gap-2 sm:grid-cols-[1fr_6rem_auto]">
      <label className="grid gap-1 text-sm">{t`Component name`}<input className="desk-input" maxLength={200} value={row.label}
        onChange={(event) => onChange(value.map((entry) => entry.key === row.key ? { ...entry, label: event.target.value } : entry))} /></label>
      <label className="grid gap-1 text-sm">{t`Quantity`}<CommitNumberBox live className="desk-input" min={1} max={999} value={row.quantity}
        onCommit={next => onChange(value.map((entry) => entry.key === row.key ? { ...entry, quantity: next } : entry))} /></label>
      <button className="desk-button-danger self-end" type="button" onClick={() => onChange(value.filter((entry) => entry.key !== row.key))}>{t`Remove`}</button>
    </div>)}
    <button className="desk-button-ghost" type="button" disabled={value.length >= 50}
      onClick={() => onChange([...value, { key: crypto.randomUUID(), label: "", quantity: 1 }])}>{t`Add component`}</button>
  </fieldset>;
}
