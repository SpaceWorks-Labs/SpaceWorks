import { t } from "@lingui/core/macro";
import { PublicLayout, CenteredCardLayout } from "../../components/layouts";
import { publicPageChrome } from "./PublicPageChrome";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { Card, ErrorText } from "../../components/ui";
import { LogoLoader } from "../../components/LogoLoader";
import { useSessionCheck } from "../auth/sessionCheck";
import { StructuredApiError, tenantPublicRequest } from "../../lib/api";
import { useTenant, useTenantPath } from "../../lib/tenant";
import { useTenantBranding } from "../../lib/useTenantBranding";
import { useTenantBootstrap } from "./usePublicInventory";
import { EventFeedbackFields } from "../events/programme/EventFeedbackFields";
import { customAnswerErrors, validateCustomAnswers, type CustomAnswers, type CustomFormQuestion } from "../forms/customFormTypes";
import { BoxArt } from "../../components/BoxSpinner";
import { isRetryable, sessionUnknownMessage } from "../../lib/api/errors";
import { anyFilled, useUnsavedWork } from "../../lib/unsavedWork";

/** persona-fx-public (decided class): typed, translated copy for a refused submission, never the raw request text. */
function submitErrorText(error: unknown): string {
  const status = error instanceof StructuredApiError ? error.status : undefined;
  if (status === 409) return t`Feedback was already sent for this registration with different answers.`;
  // One uniform 404 for every eligibility mismatch: the copy must not say which part failed.
  if (status === 404) return t`We couldn't match this to an attended registration. Check the email you registered with.`;
  if (status === 401) return t`Sign in to share your feedback.`;
  if (status === 429) return t`Please slow down. Too many requests were made; wait a moment and retry.`;
  if (status === 400) return t`Check the form and try again.`;
  return t`Couldn't send your feedback. Try again.`;
}

type FeedbackForm = {
  event: { title: string; starts_at: string; ends_at: string };
  survey: { title: string; thank_you_text: string; questions: CustomFormQuestion[] };
  mode: "anonymous" | "certificate" | "identified";
  requires_auth: boolean;
  certificate: { id: number; status: string; revision: number } | null;
};

function feedbackPath(slug: string, token: string) {
  return `/public/${encodeURIComponent(slug)}/events/${encodeURIComponent(token)}/feedback/`;
}

export function PublicEventFeedbackPage() {
  const { slug, publicToken = "" } = useParams();
  const tenant = useTenant();
  const makerspaceSlug = tenant.mode === "single" ? tenant.slug : slug ?? "";
  const bootstrapQuery = useTenantBootstrap(makerspaceSlug, tenant.mode === "central");
  const bootstrap = tenant.mode === "single" ? tenant.bootstrap : bootstrapQuery.data;
  const brandStyle = useTenantBranding(bootstrap);
  const tenantPath = useTenantPath(makerspaceSlug);
  const path = feedbackPath(makerspaceSlug, publicToken);
  const [answers, setAnswers] = useState<CustomAnswers>({});
  const [email, setEmail] = useState("");
  useUnsavedWork(email !== "" || anyFilled(answers));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const form = useQuery({
    queryKey: ["public-event-feedback", makerspaceSlug, publicToken],
    queryFn: () => tenantPublicRequest<FeedbackForm>(makerspaceSlug, path),
  });
  const [session, setSession] = useSessionCheck(undefined, { enabled: Boolean(form.data?.requires_auth), keepToken: true });
  const submit = useMutation({
    mutationFn: () => tenantPublicRequest<{ thank_you_text: string; certificate: FeedbackForm["certificate"] }>(makerspaceSlug, path, {
      method: "POST", body: JSON.stringify({ answers, ...(form.data?.mode === "certificate" ? { email } : {}) }),
    }),
    onSuccess: () => {
      setAnswers({}); setEmail(""); setErrors({});
    },
  });
  const apiErrors = submit.error instanceof StructuredApiError ? submit.error.body.answers : undefined;

  if (submit.data) return <div style={brandStyle}><CenteredCardLayout state={{ status: "ready" }} media={{ icon: "CheckCircle", tone: "success" }} title={t`Thank you`}
    body={<>{submit.data.thank_you_text || t`Your response was recorded.`}{submit.data.certificate ? <p className="mt-3">{t`Your certificate is being prepared. Download it from your event history.`}</p> : null}</>}
    primary={submit.data.certificate ? { label: t`Open your event history`, href: tenantPath("member/events/history") } : { label: t`Open member area`, href: tenantPath("member") }} /></div>;
  const unavailable = form.error instanceof StructuredApiError && (form.error.status === 400 || (form.error.status === 404 && form.error.code === "not_found"));
  if (form.error || (!form.isLoading && !form.data)) return <div style={brandStyle}><CenteredCardLayout state={{ status: "ready" }} title={t`Feedback unavailable`} body={form.error && !unavailable ? (isRetryable(form.error) ? t`Couldn't load this survey. Try again.` : t`This survey isn't available.`) : t`This survey is closed, the event has not ended yet, or the link is invalid.`}
    content={form.error && !unavailable ? (isRetryable(form.error) ? <button type="button" className="desk-button" onClick={() => { void form.refetch(); }}>{t`Retry`}</button> : null) : undefined} primary={{ label: t`Back to events`, href: tenantPath("events") }} /></div>;
  const data = form.data;
  const name = bootstrap?.branding.display_name || bootstrap?.makerspace.name || "Makerspace";
  return <div style={brandStyle}><PublicLayout {...publicPageChrome(makerspaceSlug, name, tenantPath, bootstrap)} width="narrow"
    header={{ eyebrow: data?.event.title, title: data?.survey.title ?? t`Event feedback`, subtitle: data?.mode === "anonymous" ? t`We don't store who sent this.` : data?.mode === "identified" ? t`Sign in so the organisers know this came from an attendee.` : t`Certificates go to people marked as attended.` }}
    state={form.isLoading ? { status: "loading" } : { status: "ready" }}>
    {data ? <>
      {data.requires_auth && session === "checking" ? <LogoLoader label={t`Checking your sign-in…`} />
        : data.requires_auth && session === "unknown" ? <ErrorText message={sessionUnknownMessage()} onRetry={() => setSession("checking")} />
        : data.requires_auth && session === "out" ? <Card><p>{data.mode === "certificate" ? t`Sign in to get your certificate.` : t`Sign in to share your feedback.`}</p><Link className="desk-button-brand mt-3" to={tenantPath("member")}>{t`Member sign in`}</Link></Card> : null}
      <form className="desk-panel mt-5 grid gap-5 p-5" onSubmit={event => { event.preventDefault(); const next = validateCustomAnswers(data.survey.questions, answers); setErrors(next); if (!Object.keys(next).length) submit.mutate(); }}>
        <EventFeedbackFields schema={data.survey.questions} answers={answers} onChange={setAnswers} errors={{ ...errors, ...customAnswerErrors(apiErrors) }} yesNoAsCheckbox />
        {data.mode === "certificate" ? <label className="grid gap-1"><span className="text-sm font-semibold text-ink">{t`Registration email`}</span><input className="desk-input" type="email" required value={email} onChange={event => setEmail(event.target.value)} /></label> : null}
        <button className="desk-button-brand" type="submit" disabled={submit.isPending || (data.requires_auth && session !== "in")}>{submit.isPending ? <><BoxArt size={16} mono />{t`Submitting…`}</> : t`Submit feedback`}</button>
        {submit.error ? <p className="text-sm text-danger" role="alert">{submitErrorText(submit.error)}</p> : null}
      </form>
    </> : null}
  </PublicLayout></div>;
}
