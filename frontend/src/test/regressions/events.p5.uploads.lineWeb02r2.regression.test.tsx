// line-web-02 round 2, P5-F14: staged form uploads tell an empty file from an oversized one and recompute busy after an abort.
import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { useFormUploads, uploadPrivateFile } from "../../features/events/stagedForms/uploads";

vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

const binding = { expected_version: 1, expected_response_version: 1, question_id: "q" };
const signal = () => new AbortController().signal;

it("P5-F14 names an empty file as empty", async () => {
  await expect(uploadPrivateFile("/p/", new File([], "empty.pdf", { type: "application/pdf" }), binding, signal())).rejects.toThrow("This file is empty.");
  expect(memberRequest).not.toHaveBeenCalled();
});
it("P5-F14 names an oversized file by the limit", async () => {
  const big = new File([new Uint8Array(10 * 1024 ** 2 + 1)], "big.pdf", { type: "application/pdf" });
  await expect(uploadPrivateFile("/p/", big, binding, signal())).rejects.toThrow("Choose a file of at most 10 MiB.");
  expect(memberRequest).not.toHaveBeenCalled();
});

it("P5-F14 recomputes busy after an upload is aborted by a path change", async () => {
  vi.mocked(memberRequest).mockImplementation((_path, init) => new Promise((_resolve, reject) =>
    init?.signal?.addEventListener("abort", () => reject(new Error("aborted")))) as never);
  const { result, rerender } = renderHook(({ path }) => useFormUploads(path, { expected_version: 1, expected_response_version: 1 }), { initialProps: { path: "/a/files/" } });
  let pending: Promise<unknown> = Promise.resolve();
  act(() => { pending = result.current.upload({ id: "q" } as never, [new File(["x"], "cv.pdf", { type: "application/pdf" })]).catch(() => undefined); });
  expect(result.current.busy).toBe(true);
  act(() => { rerender({ path: "/b/files/" }); });
  await act(async () => { await pending; });
  expect(result.current.busy).toBe(false);
});
