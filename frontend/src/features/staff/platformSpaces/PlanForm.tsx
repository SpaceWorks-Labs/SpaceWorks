import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Field } from "../../../components/ui";
import { toast } from "../../../components/ui/toastStore";
import { actionFieldErrors } from "./ActionDialog";
import { limitHint } from "./limitCopy";
import { BYTE_LIMIT_KEYS, LIMIT_KEYS, limitLabels, useDryRunPlan, useSavePlan, lowersPlan, type HostingPlan, type LimitKey, type OverLimitSpace, type PlanBody, type PlanSaveResult } from "./plansApi";
import { OverLimitSummary } from "./OverLimitSummary";
import { currencyExponent, minorToDecimal } from "../../../lib/money";
import { moduleKeys, moduleLabel, moduleList } from "../../../lib/moduleLabels";
import { BoxArt } from "../../../components/BoxSpinner";
import { boxText, readTypedNumber } from "../../../lib/typedNumber";
import { useUnsavedWork } from "../../../lib/unsavedWork";

const MIB = 1024 * 1024;
const PLAN_FIELDS = ["name", "key", "price_minor", "currency", "billing_period", "trial_days", "description"];

type Draft = { key: string; name: string; description: string; is_active: boolean; trial_days: string; price: string; currency: string;
  billing_period: PlanBody["billing_period"]; modules: string[]; limits: Record<LimitKey, string> };

const limitText = (key: LimitKey, value: number) => String(BYTE_LIMIT_KEYS.has(key) ? Number((value / MIB).toFixed(3)) : value);

function draftOf(plan?: HostingPlan): Draft {
  const limits = Object.fromEntries(LIMIT_KEYS.map(key => {
    const value = plan?.limits[key];
    return [key, value === null || value === undefined ? "" : limitText(key, value)];
  })) as Record<LimitKey, string>;
  return { key: plan?.key ?? "", name: plan?.name ?? "", description: plan?.description ?? "", is_active: plan?.is_active ?? true,
    trial_days: String(plan?.trial_days ?? 0), price: plan ? minorToDecimal(plan.price_minor, plan.currency) : "0", currency: plan?.currency ?? "USD",
    billing_period: plan?.billing_period ?? "monthly", modules: [...(plan?.allowed_modules ?? [])], limits };
}

/** Create or edit one hosting plan. Empty limits are unlimited; storage is entered in MiB and stored in bytes. */
/** line-platform-02-r2: `over_limit` lists at most 50 spaces; `over_limit_total` counts every one ("nothing is over" is 0). */
const overCount = (result: PlanSaveResult) => result.over_limit_total ?? result.over_limit?.length ?? 0;

export function PlanForm({ plan, onDone }: { plan?: HostingPlan; onDone: () => void }) {
  const save = useSavePlan(plan?.id ?? null);
  const dry = useDryRunPlan(plan?.id ?? 0);
  const [preview, setPreview] = useState<{ body: PlanBody; spaces: OverLimitSpace[]; total?: number } | null>(null);
  const [loaded] = useState(() => draftOf(plan));
  const [draft, setDraft] = useState(loaded);
  // The form takes the place of the plan list, so the keyboard would otherwise be left on a button that is gone.
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => { first.current?.focus(); }, []);
  const [over, setOver] = useState<{ spaces: OverLimitSpace[]; total?: number } | null>(null);
  // A feature ticked off and on again moves to the end of the list, which is no change.
  const content = (row: Draft) => JSON.stringify({ ...row, modules: [...row.modules].sort() });
  useUnsavedWork(!over && content(draft) !== content(loaded));
  const set = <K extends keyof Draft>(key: K, value: Draft[K]) => setDraft(current => ({ ...current, [key]: value }));
  // r4 F3 (decision 2326): every box is read by the one reader. These are type="number" boxes, whose text uses a point
  // ("en-US"); text the browser could not read arrives as boxText's mark and is refused, never "no limit".
  const read = (text: string, decimals: number) => readTypedNumber(text, decimals, "en-US");
  const limitRead = (key: LimitKey) => read(draft.limits[key], BYTE_LIMIT_KEYS.has(key) ? 6 : 0);
  const limitProblem = (key: LimitKey) => { const typed = limitRead(key); return typed.state === "unreadable" || (typed.state === "number" && typed.value < 0)
    ? BYTE_LIMIT_KEYS.has(key) ? t`Enter a number of 0 or more, or leave it empty for no limit.` : t`Enter a whole number of 0 or more, or leave it empty for no limit.` : undefined; };
  const badLimit = LIMIT_KEYS.some(key => limitProblem(key));
  const price = read(draft.price, currencyExponent(draft.currency));
  const trial = read(draft.trial_days, 0);
  // Decision 2273: an emptied price or trial is refused, never saved as a free plan or no trial (line-web-04b r3 F1).
  const blankPrice = price.state === "empty";
  const blankTrial = trial.state === "empty";
  const valid = /^[a-z0-9]+(-[a-z0-9]+)*$/.test(draft.key) && draft.name.trim() && trial.state === "number" && trial.value >= 0
    && price.state === "number" && price.value >= 0 && /^[A-Za-z]{3}$/.test(draft.currency) && !badLimit;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!valid || save.isPending || dry.isPending) return;
    const limits = Object.fromEntries(LIMIT_KEYS.map(key => {
      const text = draft.limits[key].trim();
      const saved = plan?.limits[key];
      // A limit nobody edited keeps its exact stored bytes; the box shows it rounded.
      if (saved !== null && saved !== undefined && text === limitText(key, saved)) return [key, saved];
      const typed = limitRead(key);
      return [key, typed.state !== "number" ? null : BYTE_LIMIT_KEYS.has(key) ? Math.round(typed.value * MIB) : typed.value];
    }));
    const body: PlanBody = { key: draft.key, name: draft.name.trim(), description: draft.description.trim(), is_active: draft.is_active,
      trial_days: trial.state === "number" ? trial.value : 0, price_minor: price.state === "number" ? Math.round(price.value * 10 ** currencyExponent(draft.currency)) : 0, currency: draft.currency.toUpperCase(),
      billing_period: draft.billing_period, limits, allowed_modules: draft.modules };
    // Decision 1132(c): an edit that lowers a limit or removes a feature is tried first, so the operator sees who it
    // would leave over before anything is saved. The post-save list below stays as the fallback.
    if (plan && lowersPlan(plan, body)) {
      dry.mutate(body, { onSuccess: result => { if (overCount(result)) setPreview({ body, spaces: result.over_limit ?? [], total: result.over_limit_total }); else commit(body); } });
    } else commit(body);
  };
  const commit = (body: PlanBody) => save.mutate(body, { onError: () => setPreview(null), onSuccess: (saved) => {
    toast(plan ? t`Plan saved.` : t`Plan created.`);
    setPreview(null);
    // A saved plan that leaves spaces over it stays on screen until the operator has read who (decision 1132c).
    if (overCount(saved)) setOver({ spaces: saved.over_limit ?? [], total: saved.over_limit_total }); else onDone();
  } });
  // UX-D (decision 1100): a 400 sits on the field it names; anything else stays in the alert below.
  const errors = actionFieldErrors(save.error ?? dry.error, PLAN_FIELDS);
  if (preview) return <OverLimitSummary spaces={preview.spaces} total={preview.total} onDone={() => setPreview(null)} confirm={{ onConfirm: () => commit(preview.body), pending: save.isPending }} />;
  if (over) return <OverLimitSummary spaces={over.spaces} total={over.total} onDone={onDone} />;
  return <form className="grid gap-4" aria-label={plan ? t`Edit ${ph({ name: plan.name })}` : t`New plan`} onSubmit={submit} noValidate>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Name`} error={errors.on("name")}><input ref={first} className="desk-input" value={draft.name} onChange={event => set("name", event.target.value)} /></Field>
      <Field label={t`Short name`} error={errors.on("key")} hint={t`Used in links and exports: lowercase letters, numbers and hyphens, for example community-basic.`}><input className="desk-input" value={draft.key} autoCapitalize="none" onChange={event => set("key", event.target.value)} /></Field>
      <Field label={t`Price`} error={blankPrice ? t`Enter a price. Use 0 for a free plan.` : price.state === "unreadable" ? t`Enter the price as a number, like 12.50.` : errors.on("price_minor")} hint={t`What a space on this plan pays per billing period. 0 for free.`}><input className="desk-input" type="number" min={0} step="any" value={draft.price.replace("\u0000", "")} onChange={event => set("price", boxText(event.target))} /></Field>
      <Field label={t`Currency`} error={errors.on("currency")} hint={t`Three letters, for example USD or EUR.`}><input className="desk-input" maxLength={3} value={draft.currency} onChange={event => set("currency", event.target.value)} /></Field>
      <Field label={t`Billing period`} error={errors.on("billing_period")} hint={t`How often an invoice is raised.`}>
        <select className="desk-input" value={draft.billing_period} onChange={event => set("billing_period", event.target.value as Draft["billing_period"])}>
          <option value="monthly">{t`Monthly`}</option><option value="yearly">{t`Yearly`}</option><option value="none">{t`No recurring bill`}</option>
        </select>
      </Field>
      <Field label={t`Trial days`} error={blankTrial ? t`Enter the trial days. Use 0 for no trial.` : trial.state === "unreadable" ? t`Enter the trial days as a whole number.` : errors.on("trial_days")} hint={t`Free days before the first invoice. 0 means no trial.`}><input className="desk-input" type="number" min={0} value={draft.trial_days.replace("\u0000", "")} onChange={event => set("trial_days", boxText(event.target))} /></Field>
    </div>
    <Field label={t`Description`} error={errors.on("description")} hint={t`Shown to people choosing a plan.`}><textarea className="desk-input min-h-20" value={draft.description} onChange={event => set("description", event.target.value)} /></Field>
    <fieldset className="grid gap-3 sm:grid-cols-3">
      <legend className="mb-1 text-sm font-semibold text-ink">{t`Limits — leave a box empty for no limit`}</legend>
      {LIMIT_KEYS.map(key => <Field key={key} label={key === "storage" ? t`Storage (MB)` : key === "upload_bytes" ? t`Largest file (MB)` : limitLabels()[key]} hint={limitHint(key)} error={limitProblem(key)}>
        <input className="desk-input" type="number" min={0} step={BYTE_LIMIT_KEYS.has(key) ? "any" : 1} inputMode={BYTE_LIMIT_KEYS.has(key) ? "decimal" : "numeric"} placeholder={t`Unlimited`} value={draft.limits[key].replace("\u0000", "")}
          onChange={event => set("limits", { ...draft.limits, [key]: boxText(event.target) })} />
      </Field>)}
    </fieldset>
    <ModulePicker value={draft.modules} onChange={modules => set("modules", modules)} />
    {plan && plan.space_count > 0 ? <p className="text-sm text-muted">{t`Lowering a limit or removing a feature never deletes anything. Spaces already above it keep what they have but can't add more; after you save, you see which spaces that is.`}</p> : null}
    <label className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={draft.is_active} onChange={event => set("is_active", event.target.checked)} />{t`Available for new spaces (untick to retire the plan; spaces already on it keep it)`}</label>
    {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    <div className="flex flex-wrap gap-2">
      <button type="submit" className="desk-button-primary" disabled={!valid || save.isPending || dry.isPending}>{save.isPending || dry.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : plan ? t`Save plan` : t`Create plan`}</button>
      <button type="button" className="desk-button" onClick={onDone}>{t`Cancel`}</button>
    </div>
  </form>;
}

/** The plan's allowed modules as translated checkboxes; nothing ticked means every feature. A key this
 * build no longer names (a retired module) stays listed, so saving never drops it silently. */
function ModulePicker({ value, onChange }: { value: string[]; onChange: (modules: string[]) => void }) {
  const options = [...new Set<string>([...moduleKeys(), ...value])].sort((a, b) => moduleLabel(a).localeCompare(moduleLabel(b)));
  const toggle = (key: string, checked: boolean) => onChange(checked ? [...value, key] : value.filter(item => item !== key));
  const included = moduleList(value);
  return <fieldset className="grid gap-2">
    <legend className="mb-1 text-sm font-semibold text-ink">{t`Features this plan includes`}</legend>
    <p className="text-sm text-muted">{value.length ? t`Included: ${included}. Core features are always included.` : t`Nothing ticked: every feature is included. Tick features to limit the plan to them.`}</p>
    <div className="grid gap-x-4 sm:grid-cols-2 lg:grid-cols-3">{options.map(key => <label key={key} className="flex min-h-11 items-center gap-3 text-sm text-ink">
      <input type="checkbox" checked={value.includes(key)} onChange={event => toggle(key, event.target.checked)} />{moduleLabel(key)}</label>)}</div>
  </fieldset>;
}
