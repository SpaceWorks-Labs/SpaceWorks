import { ph, plural } from "@lingui/core/macro";

/** How long changes wait before a backup or a move copies the data. The server computes the number (decision 2262). */
export function UploadPauseNotice({ minutes }: { minutes?: number }) {
  if (!minutes) return null;
  return <p className="text-sm text-muted">{plural(ph({ minutes }), {
    one: "Before the data is copied, nobody can save changes for about # minute, so that uploads already under way can finish.",
    other: "Before the data is copied, nobody can save changes for about # minutes, so that uploads already under way can finish.",
  })}</p>;
}
