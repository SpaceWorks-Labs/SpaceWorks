import { sessionScope, useClearDeniedQuery } from '../../staff/eventProgramme/sessionScope';
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../../lib/api";
import type { Submission, SubmissionScope, Project } from "./types";

export const submissionKey = (scope: SubmissionScope) => ["member", scope.accountId, "event-submission",
  scope.makerspaceId, scope.eventId, scope.teamId, ...sessionScope()] as const;
export const memberBase = (scope: SubmissionScope) => `/member/makerspaces/${scope.makerspaceId}/events/${scope.eventId}/`;
export const teamBase = (scope: SubmissionScope) => `${memberBase(scope)}teams/${scope.teamId}/`;

const PROJECT_EXTENSIONS = new Map([
  ["application/pdf", "pdf"], ["application/zip", "zip"], ["text/csv", "csv"],
  ["image/jpeg", "jpg"], ["image/png", "png"], ["image/webp", "webp"],
  ["video/mp4", "mp4"], ["video/webm", "webm"], ["model/stl", "stl"],
]);

function downloadFilename(disposition: string) {
  const names: string[] = [];
  for (const [, key, quoted, unquoted] of disposition.matchAll(/(?:^|;)\s*(filename\*?)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^;]*))/gi)) {
    if (key.toLowerCase() === "filename") {
      names.push(quoted === undefined ? unquoted : quoted.replace(/\\(.)/g, "$1"));
      continue;
    }
    const encoded = /^UTF-8'[^']*'(.*)$/i.exec((quoted ?? unquoted).trim());
    if (encoded) {
      try { names.unshift(decodeURIComponent(encoded[1])); } catch { /* Use the plain filename. */ }
    }
  }
  return names.map(name => name.trim()).find(name => {
    const normalized = name.normalize("NFKC");
    return !!normalized.replace(/[. ]/g, "") && normalized !== "download"
      && !/[/\\:\p{C}]/u.test(name + normalized);
  });
}

export function saveProjectFile({ blob, headers }: { blob: Blob; headers: Headers }, id: string | number, extension?: string) {
  const suffix = extension || PROJECT_EXTENSIONS.get(blob.type.split(";")[0]);
  const filename = downloadFilename(headers.get("Content-Disposition") ?? "");
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename ?? `project-file-${id}${suffix ? `.${suffix}` : ""}`;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function useSubmission(scope: SubmissionScope) {
  const query = useQuery({ queryKey: submissionKey(scope), queryFn: () => memberRequest<Submission>(`${teamBase(scope)}submission/`), retry: false, gcTime: 0, staleTime: 0 });
  const denied = useClearDeniedQuery(query.error, submissionKey(scope));
  return { ...query, data: denied ? undefined : query.data };
}

export function useSubmissionCommand(scope: SubmissionScope) {
  const client = useQueryClient();
  return useMutation({ mutationFn: ({ action, version, project, operationId, stageId }: {
    action: "save" | "submit" | "withdraw"; version: number; project?: Partial<Project>; operationId: string; stageId?: number;
  }) => memberRequest<Submission>(`${teamBase(scope)}submission/${action === "save" ? "" : `${action}/`}`, {
    method: action === "save" ? "PATCH" : "POST", headers: { "Idempotency-Key": operationId },
    body: JSON.stringify({ operation_id: operationId, expected_version: version, ...project,
      ...(action === "submit" && stageId ? { stage_id: stageId } : {}) }),
  }), onSuccess: () => client.invalidateQueries({ queryKey: submissionKey(scope) }) });
}
