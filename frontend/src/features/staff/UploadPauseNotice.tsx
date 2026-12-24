import { ph, plural } from "@lingui/core/macro";

/**
 * How long changes wait before the data is copied, and for whom. The server computes both (decision 2262).
 * A move or a one-space backup stops changes in that space only; a whole-platform backup stops the whole server.
 */
export function UploadPauseNotice({ minutes, wholeServer = false }: { minutes?: number; wholeServer?: boolean }) {
  if (!minutes) return null;
  return <p className="text-sm text-muted">{wholeServer ? plural(ph({ minutes }), {
    one: "Before the data is copied, nobody can use this server for about # minute, so that uploads already under way can finish.",
    other: "Before the data is copied, nobody can use this server for about # minutes, so that uploads already under way can finish.",
  }) : plural(ph({ minutes }), {
    one: "Before the data is copied, nobody can save changes for about # minute, so that uploads already under way can finish.",
    other: "Before the data is copied, nobody can save changes for about # minutes, so that uploads already under way can finish.",
  })}</p>;
}
