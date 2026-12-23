import { t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { memberRequest, memberRequestBlob, memberRequestBlobWithHeaders } from "../../../lib/api";
import { ActionControl, Card } from "../../../components/ui";
import { memberBase, saveProjectFile, teamBase, submissionKey } from "./api";
import type { Asset, SubmissionScope } from "./types";
import { AssetPreview } from "./AssetPreview";
import { OriginalVideo } from "./OriginalVideo";
import { TextTablePreview } from "./TextTablePreview";
import { BoxSpinner } from "../../../components/BoxSpinner";

const FAILED = ["rejected", "quarantined", "aborted", "expired"];

function assetStateLabel(state: string) {
  const labels: Record<string, string> = { ready: t`Ready`, rejected: t`Rejected`, quarantined: t`Quarantined`,
    aborted: t`Upload cancelled`, expired: t`Upload expired`, uploading: t`Uploading`, uploaded: t`Uploaded`,
    validating: t`Checking file`, promoting: t`Preparing file` };
  return labels[state] ?? t`Status unavailable`;
}

export function AssetList({ scope, assetIds, publicIds, onConsent, onRemove, disabled, onReadinessChange }: {
  scope: SubmissionScope; assetIds: number[]; publicIds: number[]; disabled: boolean;
  onReadinessChange?: (ready: boolean, issue: string) => void;
  onConsent: (id: number, value: boolean) => void; onRemove: (id: number) => void;
}) {
  const [downloadFailure, setDownloadFailure] = useState<{ scope: string; id: number }>();
  const scopeKey = JSON.stringify(submissionKey(scope));
  const queries = useQueries({ queries: assetIds.map(id => ({
    queryKey: [...submissionKey(scope), "asset", id],
    queryFn: () => memberRequest<Asset>(`${teamBase(scope)}assets/${id}/`),
    retry: false, refetchInterval: (query: { state: { data: Asset | undefined; status: string } }) =>
      query.state.status === "error" || ["ready", ...FAILED].includes(query.state.data?.state ?? "") ? false : 2000,
  })) });
  const ready = queries.every(query => query.data?.state === "ready" && !query.error);
  const failed = queries.find(query => query.data && FAILED.includes(query.data.state))?.data;
  const failedName = failed?.filename || t`the failed file`;
  const issue = failed ? t`Remove ${failedName}: this file did not pass the file check.`
    : queries.some(query => query.isError) ? t`A file’s status is unavailable. Check the file before submitting.` : "";
  useEffect(() => { onReadinessChange?.(ready, issue); }, [ready, issue, onReadinessChange]);
  async function download(id: number, asset?: Asset) {
    const response = await memberRequestBlobWithHeaders(`${memberBase(scope)}assets/${id}/download/`);
    const extension = asset?.extension || /\.([a-z0-9]+)$/i.exec(asset?.filename ?? "")?.[1];
    saveProjectFile(response, id, extension);
  }
  return <section aria-label={t`Project files`} className="grid gap-3">
    {assetIds.map((id, index) => {
      const asset = queries[index].data;
      const name = asset?.filename || t`Project file`;
      const save = () => {
        setDownloadFailure(undefined);
        void download(id, asset).catch(() => setDownloadFailure({ scope: scopeKey, id }));
      };
      return <Card key={id}><div className="grid gap-3">
      <p className="break-all text-sm text-ink">{name} · <span role="status">{queries[index].isError ? t`Status unavailable` : asset?.state ? assetStateLabel(asset.state) : ""}</span>
        {!queries[index].isError && !asset?.state ? <BoxSpinner label={t`Loading…`} size={16} /> : null}</p>
      {queries[index].isError ? <ActionControl action={{ label: t`Refresh file status`, onClick: () => void queries[index].refetch() }} /> : null}
      {downloadFailure?.scope === scopeKey && downloadFailure.id === id ? <p role="alert" className="text-sm text-danger">{t`The file could not be downloaded.`}</p> : null}
      <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" disabled={disabled} checked={publicIds.includes(id)}
        onChange={event => onConsent(id, event.target.checked)} />{t`Allow this file in the published project gallery`}</label>
      <div className="flex flex-wrap gap-3"><ActionControl action={{ label: t`Download ${name}`, disabled: asset?.state !== "ready", onClick: save }} />
        <ActionControl action={{ label: t`Remove ${name} from draft`, disabled, onClick: () => onRemove(id) }} /></div>
      {queries[index].data?.state === "ready" && ((queries[index].data?.kind === "hardware-pcb" &&
        /^(?:gbr|ger|gt[lsop]|gb[lsop]|gko|gm1|g\d+|drl|xln|zip)$/.test(queries[index].data?.extension ?? "")) ||
        ["stl", "obj", "3mf", "gcode.3mf", "step", "stp", "iges", "igs"].includes(queries[index].data?.extension ?? "")) ?
        <AssetPreview assetId={id} bytes={queries[index].data?.bytes ?? 0}
          filename={queries[index].data?.filename ?? `file-${id}`} extension={queries[index].data?.extension ?? ""}
          load={signal => memberRequestBlob(`${memberBase(scope)}assets/${id}/preview/`, { signal })}
          download={save} /> : null}
      {queries[index].data?.state === "ready" && queries[index].data?.kind === "video" ?
        <OriginalVideo bytes={queries[index].data?.bytes ?? 0} playable={queries[index].data?.media_metadata?.browser_playable === true}
          load={signal => memberRequestBlob(`${memberBase(scope)}assets/${id}/download/`, { signal })}
          download={save} /> : null}
      {queries[index].data?.state === "ready" && /^(?:csv|pos|ino|py|c|h|cpp|hpp|cc|hex|scad|gcode|gco|g|nc|tap|ngc|cnc|asc)$/.test(queries[index].data?.extension ?? "") ?
        <TextTablePreview bytes={queries[index].data?.bytes ?? 0} table={queries[index].data?.extension === "csv"}
          load={signal => memberRequestBlob(`${memberBase(scope)}assets/${id}/preview/`, { signal })}
          download={save} /> : null}
    </div></Card>;
    })}
  </section>;
}
