import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";

import { StructuredApiError } from "../../../lib/api";
import { CustomFormFields } from "../../forms/CustomFormFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers, type VersionedCustomFormSchema } from "../../forms/customFormTypes";
import type { FormState } from "../../forms/types";
import type { ClaimPreview } from "./ticketingApi";

const EMPTY: FormState = { answers: {}, derivations: {}, save_choices: {}, saved_detail_versions: {} };

/** Decisions 2196 and 2246: whoever takes a place accepts the host waiver and answers the event's
 * questions themselves. `body()` returns the request body, or null while something is missing. */
export function useTransferRequirements(preview: Pick<ClaimPreview, "email_matches" | "custom_form" | "host_waiver"> | undefined,
  error: unknown) {
  const waiver = preview?.host_waiver ?? null;
  const schema: VersionedCustomFormSchema = preview?.email_matches ? preview.custom_form ?? null : null;
  const versioned = schema !== null && !Array.isArray(schema);
  const [accepted, setAccepted] = useState(false);
  const [form, setForm] = useState<FormState>(EMPTY);
  const [problems, setProblems] = useState<Record<string, string>>({});
  const operation = useRef("");
  useEffect(() => { setAccepted(false); }, [waiver?.id, waiver?.version]);
  const serverErrors = error instanceof StructuredApiError
    ? customAnswerErrors(error.body.custom_answers ?? error.body.answers) : {};

  const body = () => {
    const found = schema ? validateCustomAnswers(schema, form.answers) : {};
    if (waiver && !accepted) found.waiver = t`Accept the current host waiver.`;
    setProblems(found);
    if (Object.keys(found).length) return null;
    if (versioned && !operation.current) operation.current = crypto.randomUUID();
    return {
      ...(waiver ? { host_waiver_id: waiver.id, host_waiver_version: waiver.version, host_waiver_accepted: true } : {}),
      ...(versioned ? { form_payload: { ...form, operation_id: operation.current } }
        : schema?.length ? { custom_answers: form.answers } : {}),
    };
  };

  const fields = <>
    {waiver ? <fieldset className="grid gap-2 rounded-xl border border-line bg-panel p-3">
      <legend className="px-1 text-sm font-semibold">{t`Host waiver`}</legend>
      <p className="whitespace-pre-wrap text-sm leading-6">{waiver.body}</p>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={accepted}
        onChange={(event) => setAccepted(event.target.checked)} />
        {t`I accept this host waiver (version ${ph({ version: waiver.version })}).`}</label>
      {problems.waiver ? <p role="alert" className="text-sm text-danger">{problems.waiver}</p> : null}
    </fieldset> : null}
    {schema === null ? null : Array.isArray(schema)
      ? <CustomFormFields schema={schema} answers={form.answers as CustomAnswers} errors={{ ...serverErrors, ...problems }}
        onChange={(answers) => setForm((current) => ({ ...current, answers }))} />
      : <CustomFormFields schema={schema} answers={form.answers} formState={form} errors={{ ...serverErrors, ...problems }}
        onFormStateChange={setForm} onChange={(answers) => setForm((current) => ({ ...current, answers }))} />}
  </>;

  return { fields, body };
}
