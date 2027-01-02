import { t } from "@lingui/core/macro";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ErrorText, Field } from "../../components/ui";
import { memberRequest, setAccessToken } from "../../lib/api";
import { isRetryable, StructuredApiError } from "../../lib/api/errors";
import { BoxArt } from "../../components/BoxSpinner";

export function MemberClaimRedemption({ slug, onRedeemed }: { slug: string; onRedeemed?: () => void }) {
  const client = useQueryClient();
  const [code, setCode] = useState("");
  const submitting = useRef(false);
  const redeem = useMutation({
    mutationFn: () => memberRequest<{ access: string }>("/auth/claim/redeem", { method: "POST", body: JSON.stringify({ makerspace_slug: slug, code: code.trim() }) }),
    onSuccess: (result) => {
      setAccessToken(result.access); setCode("");
      // The principal changed. Remove account snapshots without refetching them with
      // the bounded claim token before the parent switches to its local session view.
      client.removeQueries({ queryKey: ["member"] });
      onRedeemed?.();
    },
    onSettled: () => { submitting.current = false; },
  });
  const submit = () => {
    if (!code.trim() || submitting.current) return;
    submitting.current = true;
    redeem.mutate();
  };
  const error = redeem.error;
  const codeError = error instanceof StructuredApiError && error.status === 400
    ? error.code === "invalid_claim_code" ? error.message
      : Array.isArray(error.body.code) && !error.detail ? error.body.code.join(" ") : undefined
    : undefined;
  return <section className="desk-panel p-5"><h2 className="title-panel">{t`Staff-issued claim code`}</h2>
    <p className="mt-2 text-sm text-muted">{t`Enter the code handed to you at the desk to open your temporary member session.`}</p>
    <form className="mt-3 grid gap-3" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <Field label={t`Claim code`} error={codeError}><input className="desk-input code-text" autoComplete="off" autoCapitalize="characters" spellCheck={false} required maxLength={64} value={code} disabled={redeem.isPending} onChange={(event) => { setCode(event.target.value); redeem.reset(); }} /></Field>
      <button className="desk-button-primary w-full sm:w-fit" disabled={!code.trim() || redeem.isPending}>{redeem.isPending ? <><BoxArt size={16} mono />{t`Opening session…`}</> : t`Redeem claim code`}</button>
    </form>
    {error && !codeError ? <ErrorText message={error.message} onRetry={isRetryable(error) ? submit : undefined} /> : null}
  </section>;
}
