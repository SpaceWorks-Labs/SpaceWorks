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
  // One failure stops every worker: the request is refused, so the remaining files would only be orphans.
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
      setProgress(t`Uploaded ${completed}/${ph({ itemsCount: items.length })}`);
    }
  }

  await Promise.all(
    Array.from({ length: Math.min(concurrency, items.length) }, () => worker()),
  );
  return fileIds;
}
