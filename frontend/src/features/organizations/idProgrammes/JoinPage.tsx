// /o/:organizationSlug/ids/:programmeSlug — ask to join an ID programme. Needs a signed-in
// account (the email comes from it); photo upload with consent when the programme asks for one,
// cropped to the card's photo frame first; answers can be filled from Saved details on request.
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { CenteredCardLayout } from "../../../components/layouts";
import { PhotoPicker } from "../../../components/photo-crop/PhotoPicker";
import { ErrorText } from "../../../components/ui";
import { getAccessToken, memberRequest, publicV1Request, refreshAccessToken, StructuredApiError } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { refreshUnreachable } from "../../../lib/api/sessionTokens";
import { restoreSession, sessionUnknownState } from "../../auth/sessionCheck";
import { MemberAuthPanel } from "../../members/MemberAuthPanel";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUsernameAccount } from "../../profile/username/usernameApi";
import { uploadToStorage } from "../../../lib/storageUpload";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { anyFilled, useUnsavedWork } from "../../../lib/unsavedWork";

type JoinQuestion = { key: string; label: string; type: "text" | "choice" | "email" | "phone"; required: boolean; options?: string[];
  prefill?: boolean };
type PublicProgramme = { name: string; slug: string; description: string; organization_name: string;
  photo_mode: "none" | "optional" | "required"; requires_approval: boolean; registration_open: boolean; questions: JoinQuestion[];
  state: "signed_out" | "open" | "closed" | "waiting" | "approved" | "not_approved" | "revoked" };
type Presign = { object_key: string; url: string; fields?: Record<string, string>; method?: string; headers?: Record<string, string> };

const stateCopy = (): Record<string, { title: string; body: string }> => ({
  waiting: { title: t`Waiting for approval`, body: t`We'll email you when the organiser decides.` },
  approved: { title: t`Approved — see your card`, body: t`Your card is in My cards.` },
  not_approved: { title: t`Not approved`, body: t`The organiser didn't approve this request.` },
  revoked: { title: t`Card revoked`, body: t`Ask the organiser if you think this is a mistake.` },
  closed: { title: t`Closed`, body: t`This programme isn't taking new people right now.` },
});

function useNoIndex() {
  useEffect(() => {
    const meta = Object.assign(document.createElement("meta"), { name: "robots", content: "noindex" });
    document.head.append(meta);
    return () => meta.remove();
  }, []);
}

export function JoinPage() {
  const { organizationSlug = "", programmeSlug = "" } = useParams();
  useNoIndex();
  const [restoring, setRestoring] = useState(!getAccessToken("person"));
  useEffect(() => {
    let active = true;
    if (restoring) void refreshAccessToken("person").catch(() => false)
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, [restoring]);
  const base = `/public/organizations/${encodeURIComponent(organizationSlug)}/id-programmes/${encodeURIComponent(programmeSlug)}`;
  const programme = useQuery({ queryKey: ["id-programme-join", organizationSlug, programmeSlug], enabled: !restoring, retry: false,
    queryFn: () => publicV1Request<PublicProgramme>(base) });
  const recheck = useMutation({ mutationFn: async () => { if (await restoreSession("person")) await programme.refetch(); } });
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [photo, setPhoto] = useState<Blob | null>(null);
  const [filled, setFilled] = useState<number | null>(null);
  const submitting = useRef(false);
  const refreshUnavailable = (error: Error) => {
    if (error instanceof StructuredApiError && error.status === 404) return programme.refetch();
  };
  // Opt-in: Saved details are read only when the person presses the button, and only kept in this form.
  const prefill = useMutation({ mutationFn: () => memberRequest<{ values: Record<string, string> }>(`${base}/prefill`),
    onSuccess: ({ values }) => {
      setAnswers((current) => ({ ...current, ...Object.fromEntries(Object.entries(values).filter(([key]) => !(current[key] ?? "").trim())) }));
      setFilled(Object.keys(values).length);
    }, onError: refreshUnavailable });
  const [consent, setConsent] = useState(false);
  const join = useMutation({ mutationFn: async () => {
    let photoKey = "";
    if (photo) {
      const presign = await memberRequest<Presign>(`${base}/join/photo`, { method: "POST", body: JSON.stringify({ content_type: photo.type || "image/jpeg", size: photo.size }) });
      const form = new FormData();
      Object.entries(presign.fields ?? {}).forEach(([key, value]) => form.append(key, value));
      form.append("file", photo);
      const upload = presign.method === "PUT" ? await uploadToStorage(presign.url, { method: "PUT", body: photo, headers: presign.headers })
        : await uploadToStorage(presign.url, { method: "POST", body: form });
      if (!upload.ok) throw new Error(t`Upload failed (${ph({ uploadStatus: upload.status })})`);
      photoKey = presign.object_key;
    }
    return memberRequest<{ state: string }>(`${base}/join`, { method: "POST",
      body: JSON.stringify({ answers, photo_object_key: photoKey, photo_consent: Boolean(photo) && consent }) });
  }, onSuccess: () => programme.refetch(), onError: refreshUnavailable,
  onSettled: () => { submitting.current = false; } });

  const data = programme.data;
  useUnsavedWork(data?.state === "open" && !join.isSuccess && (anyFilled(answers) || Boolean(photo)));
  // The request goes out under the signed-in account's email, so the form says which account that is.
  const account = useUsernameAccount(data?.state === "open").data;
  // A missing or switched-off programme stays one enumeration-safe answer. An outage (5xx, 429, no response) is
  // retryable; a refusal (403) keeps its explanation and the Home way out, without a Retry (decision 588).
  const failed = programme.error && !(programme.error instanceof StructuredApiError && programme.error.status === 404) ? programme.error : null;
  if (!restoring && failed) return isRetryable(failed)
    ? <CenteredCardLayout state={{ status: "error", error: failed.message, onRetry: () => { void programme.refetch(); } }}
      title={t`Programme sign-up`} body={null} primary={{ label: t`Home`, href: "/" }} />
    : <CenteredCardLayout state={{ status: "ready" }} title={t`Programme sign-up`} body={failed.message} primary={{ label: t`Home`, href: "/" }} />;
  if (restoring || programme.isError || !data) return <CenteredCardLayout state={restoring || programme.isLoading ? { status: "loading" } : { status: "ready" }}
    title={t`We can't find this programme`} body={t`The link may be wrong, or the programme has closed.`} primary={{ label: t`Home`, href: "/" }} />;
  // Without a session the public read answers "signed out"; after an outage of the refresh nobody knows that yet.
  if (data.state === "signed_out" && (recheck.isPending || refreshUnreachable("person"))) return <CenteredCardLayout eyebrow={data.organization_name} title={data.name} body={null}
    state={recheck.isPending ? { status: "loading" } : sessionUnknownState(() => recheck.mutate())} primary={{ label: t`Home`, href: "/" }} />;
  if (data.state === "signed_out") return <MemberAuthPanel eyebrow={data.organization_name}
    context={<div className="grid gap-1 text-sm text-muted"><p className="font-semibold text-ink">{data.name}</p>
      {data.description ? <p className="whitespace-pre-line">{data.description}</p> : null}
      <p>{t`Sign in or create an account to ask for this card.`}</p></div>}
    onAuthenticated={() => { void programme.refetch(); }} />;
  const done = stateCopy()[data.state];
  if (done) return <CenteredCardLayout state={{ status: "ready" }} eyebrow={data.organization_name} title={done.title} body={done.body}
    primary={data.state === "approved" ? { label: t`Open My cards`, href: "/member/cards" } : { label: t`Home`, href: "/" }} />;
  const missing = data.questions.some((question) => question.required && !(answers[question.key] ?? "").trim()) ? t`Answer every question that isn't optional.`
    : data.photo_mode === "required" && !photo ? t`Add your photo.`
    : photo && !consent ? t`Agree to how your photo is stored and printed.` : "";
  const who = account?.email || account?.display_name;

  return <CenteredCardLayout state={{ status: "ready" }} width="wide" eyebrow={data.organization_name} title={data.name}
    body={data.description || (data.requires_approval ? t`The organiser approves each request.` : t`Your card is issued straight away.`)}
    content={<form id="programme-join-form" className="grid gap-3" onSubmit={(event) => {
      event.preventDefault();
      if (missing || submitting.current || join.isSuccess) return;
      submitting.current = true;
      join.mutate();
    }}>
      {who ? <p className="break-words text-sm text-muted">{t`Signed in as ${who}`}</p> : null}
      {data.questions.some((question) => question.prefill) ? <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="desk-button-ghost min-h-11" disabled={prefill.isPending} onClick={() => prefill.mutate()}>
          {prefill.isPending ? <><BoxArt size={16} mono />{t`Filling…`}</> : t`Fill from my Saved details`}</button>
        <LiveStatus as="span" aria-live="polite" className="text-xs text-muted">{filled === null ? t`Only fills empty answers; check them before sending.`
          : filled ? plural(filled, { one: "Filled # answer. Check it before sending.", other: "Filled # answers. Check them before sending." }) : t`Nothing in your Saved details matches these questions.`}</LiveStatus>
      </div> : null}
      {data.questions.map((question) => <label key={question.key} className="grid gap-1 text-sm font-semibold text-ink">
        <span>{question.required ? question.label : t`${ph({ questionLabel: question.label })} (optional)`}</span>
        {question.type === "choice" ? <select className="desk-input min-h-11" value={answers[question.key] ?? ""} required={question.required}
          onChange={(event) => setAnswers({ ...answers, [question.key]: event.target.value })}>
          <option value="">{t`Choose…`}</option>{(question.options ?? []).map((option) => <option key={option}>{option}</option>)}</select>
          : <input className="desk-input min-h-11" type={question.type === "email" ? "email" : question.type === "phone" ? "tel" : "text"}
            required={question.required} value={answers[question.key] ?? ""} maxLength={200}
            onChange={(event) => setAnswers({ ...answers, [question.key]: event.target.value })} />}
      </label>)}
      {data.photo_mode !== "none" ? <div className="grid gap-2">
        <p className="text-sm font-semibold text-ink">{data.photo_mode === "optional" ? t`Photo (optional)` : t`Photo`}</p>
        <PhotoPicker aspect={18 / 22} chooseLabel={photo ? t`Change the photo` : t`Choose a photo`} onPhoto={setPhoto} />
        {photo ? <p className="text-xs text-muted">{t`Photo cropped and ready. It is only uploaded when you send this request.`}</p> : null}
        {photo ? <label className="flex min-h-11 items-center gap-2 text-sm text-ink"><input type="checkbox" className="h-5 w-5" checked={consent}
          onChange={(event) => setConsent(event.target.checked)} />{t`I agree my photo is stored privately and printed on my card.`}</label> : null}
      </div> : null}
      {join.error || prefill.error ? <ErrorText message={(join.error ?? prefill.error)?.message} /> : null}
      <button type="submit" hidden aria-hidden="true" tabIndex={-1} />
    </form>}
    primary={{ label: t`Ask to join`, pending: join.isPending, pendingLabel: t`Sending…`, disabled: Boolean(missing) || join.isSuccess,
      disabledReason: missing || undefined, onClick: () => (document.getElementById("programme-join-form") as HTMLFormElement | null)?.requestSubmit() }}
    escape={{ label: t`Home`, href: "/" }} />;
}
