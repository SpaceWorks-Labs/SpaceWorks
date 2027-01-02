import { t } from "@lingui/core/macro";
import { Field } from "../../../components/ui";
import { reasonIsValid } from "./format";
import { reasonCodeLabel } from "./labels";

/**
 * Decision 2092 (P6-F8): staff choose a reason from the codes the server offers for this command, instead of
 * typing a machine code into a button that stays disabled without a word. A server that predates the list
 * leaves the typed field, now with the format named and a live error.
 */
export function ReasonCodeField({ label, value, onChange, codes }: {
  label: string; value: string; onChange: (value: string) => void; codes?: readonly string[];
}) {
  if (codes?.length) {
    return <Field label={label}><select className="desk-input" value={value} onChange={event => onChange(event.target.value)}>
      <option value="">{t`Choose a reason`}</option>
      {codes.map(code => <option key={code} value={code}>{reasonCodeLabel(code)}</option>)}
    </select></Field>;
  }
  const invalid = value !== "" && !reasonIsValid(value);
  return <Field label={label} hint={t`Lowercase letters, digits and underscores, starting with a letter, for example duplicate_record.`}
    error={invalid ? t`Use only lowercase letters, digits and underscores, starting with a letter.` : ""}>
    <input className="desk-input" value={value} onChange={event => onChange(event.target.value)} /></Field>;
}
