import { ph, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { BoxArt } from "../../components/BoxSpinner";
import { CenteredCardLayout } from "../../components/layouts";
import { ErrorBlock } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";
import { formatTime } from "../../lib/format";
import { sessionUnknownState, useSessionCheck } from "../auth/sessionCheck";
import { PausedCopyHint } from "../platformNotices/OperatorContact";
import { MemberAuthPanel } from "./MemberAuthPanel";
import { exportDownload } from "./memberAccountApi";

/**
 * Decision 2365: one finished file, by the link the platform operator sent. It reads nothing of the space, so it works
 * while the space is paused; the server decides whether the file belongs to the signed-in person.
 */
export function PreparedCopyPage() {
  const { spaceId = "", jobId = "" } = useParams();
  const [session, setSession] = useSessionCheck("person");
  const download = useMutation({ mutationFn: () => exportDownload(Number(spaceId), encodeURIComponent(jobId)) });
  const title = t`Your data`;
  const primary = { label: t`Home`, href: "/" };
  if (session === "unknown") return <CenteredCardLayout title={title} body={null} primary={primary} state={sessionUnknownState(() => setSession("checking"))} />;
  if (session === "out") return <MemberAuthPanel context={<p className="text-sm text-muted">{t`Sign in to download the copy of your data.`}</p>}
    onAuthenticated={() => setSession("in")} />;
  return <CenteredCardLayout title={title} width={480} primary={primary} state={{ status: session === "checking" ? "loading" : "ready" }}
    body={t`The copy of your data that was prepared for you.`}
    content={<div className="grid gap-3">
      <button type="button" className="desk-button-brand" disabled={download.isPending} aria-busy={download.isPending || undefined} onClick={() => download.mutate()}>
        {download.isPending ? <><BoxArt size={16} mono />{t`Preparing the link…`}</> : t`Prepare download link`}</button>
      <ErrorBlock error={download.error} />
      {/* The space is paused and this file is not one the operator prepared: say who can make one (decision 2365). */}
      {download.error instanceof StructuredApiError && download.error.code === "space_suspended" ? <PausedCopyHint /> : null}
      {download.data ? <p className="flex flex-wrap items-center gap-3 text-sm text-muted"><a className="desk-button-primary w-full sm:w-auto" href={download.data.url} rel="noreferrer">{t`Download ZIP`}</a>
        <span>{t`This link expires at ${ph({ expiresAt: formatTime(download.data.expires_at) })}.`}</span></p> : null}
    </div>} />;
}
