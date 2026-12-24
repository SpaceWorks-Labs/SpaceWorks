/** line-web-04a-r2 F2: a failed upload waits for the ones still running, and writes no progress after the failure. */
import { expect, it, vi } from "vitest";
import { uploadPrintFilesBounded, type PublicPrintUploadItem } from "./PublicPrintUploads";

const item = (name: string): PublicPrintUploadItem => ({ file: new File(["x"], name), kind: "stl" });

it("does not settle until every running upload has finished", async () => {
  let finishB: (id: number) => void = () => undefined;
  const uploadOne = vi.fn((entry: PublicPrintUploadItem) => entry.file.name === "a.stl"
    ? Promise.reject(new Error("storage refused"))
    : entry.file.name === "b.stl" ? new Promise<number>(resolve => { finishB = resolve; }) : Promise.resolve(3));
  const progress = vi.fn();
  let settled = false;
  const run = uploadPrintFilesBounded([item("a.stl"), item("b.stl"), item("c.stl")], uploadOne, progress, 3)
    .catch((error: Error) => { settled = true; return error; });
  await new Promise(resolve => setTimeout(resolve, 0));
  expect(settled).toBe(false);
  const calls = progress.mock.calls.length;
  finishB(2);
  const error = await run;
  expect(settled).toBe(true);
  expect((error as Error).message).toBe("storage refused");
  // Nothing after the failure: "Uploaded" lines from b and c would reappear after the page cleared the text.
  expect(progress.mock.calls.slice(calls).length).toBe(0);
  expect(progress.mock.calls.map(([message]) => message).filter(message => String(message).startsWith("Uploaded"))).toEqual([]);
});
