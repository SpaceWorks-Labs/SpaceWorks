import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { Paperclip } from "lucide-react";

import type { FileReference } from "../forms/types";

function references(value: unknown): FileReference[] {
  return Array.isArray(value) ? value.filter((item): item is FileReference => Boolean(item) && typeof item === "object" && Number.isSafeInteger((item as FileReference).asset_id)) : [];
}

/**
 * One button per file an applicant attached (decision 989). Opening asks the server for a short-lived signed link, so
 * nothing is public and the server checks, on every open, that the reader may see this request's files.
 */
export function ApplicationFileLinks({ value, open }: { value: unknown; open: (reference: FileReference) => Promise<void> }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const files = references(value);
  if (!files.length) return <span>{t`No files`}</span>;
  return <span className="grid gap-2">
    {files.map((file, index) => <span key={file.asset_id} className="flex items-center gap-2">
      <Paperclip size={20} aria-hidden="true" />
      <button type="button" className="desk-button" disabled={busy !== null} onClick={() => {
        setBusy(file.asset_id); setFailed(false);
        open(file).catch(() => setFailed(true)).finally(() => setBusy(null));
      }}>{busy === file.asset_id ? t`Opening…` : t`Open file ${ph({ number: index + 1 })}`}</button>
    </span>)}
    {failed ? <span role="alert" className="text-sm text-danger">{t`Couldn’t open the file. Try again.`}</span> : null}
  </span>;
}
