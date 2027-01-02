import { ph, t } from "@lingui/core/macro";

export type PublicPrintUploadItem = {
  file: File;
  kind: "stl" | "screenshot";
};

type UploadProgress = (message: string) => void;
type UploadOne = (item: PublicPrintUploadItem) => Promise<number>;

export async function uploadPrintFilesBounded(
  items: PublicPrintUploadItem[],
  uploadOne: UploadOne,
  setProgress: UploadProgress,
  concurrency = 3,
) {
  if (!items.length) return [];
  const fileIds: number[] = [];
  let nextIndex = 0;
  let completed = 0;
  // One failure stops every worker from taking a new file: the request is refused, so the rest would only be orphans.
  let failed = false;

  async function worker() {
    while (!failed && nextIndex < items.length) {
      const index = nextIndex;
      nextIndex += 1;
      setProgress(t`Uploading ${ph({ completed: completed + 1 })}/${ph({ itemsCount: items.length })}`);
      try {
        fileIds[index] = await uploadOne(items[index]);
      } catch (error) {
        failed = true;
        throw error;
      }
      completed += 1;
      // A file that finishes after another failed is kept for the retry, but the progress line stays cleared.
      if (!failed) setProgress(t`Uploaded ${completed}/${ph({ itemsCount: items.length })}`);
    }
  }

  // Wait for every running upload before failing (line-web-04a-r2 F2). Failing at the first rejection unlocked
  // Send while other files were still uploading, so a retry sent them again and, with new file ids, could queue
  // the same job twice under a new Idempotency-Key.
  const results = await Promise.allSettled(
    Array.from({ length: Math.min(concurrency, items.length) }, () => worker()),
  );
  const rejected = results.find((result): result is PromiseRejectedResult => result.status === "rejected");
  if (rejected) throw rejected.reason;
  return fileIds;
}
