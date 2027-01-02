import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest } from "../../../lib/api";
import { prepareInlineUpload, uploadPrivateFile, type UploadAsset } from "./uploads";
vi.mock("../../../lib/api", () => ({ memberRequest: vi.fn() }));
const path = "/member/makerspaces/2/events/41/stage-forms/11/files/";
const asset: UploadAsset = { asset_id: 91, version: 1, generation: 2, sha256: "", state: "initiated",
  upload: { method: "POST", url: "https://storage.example.test/staging", fields: { key: "staging/opaque", policy: "signed" }, expires_at: "2099-12-01T10:00:00Z" } };
// Presigned uploads go only to the deployment's allowlisted storage origins (uploadPolicy.uploadToPresigned).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example.test"); });
afterEach(() => { vi.clearAllMocks(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.useRealTimers(); });
describe("private stage and receipt upload transport", () => {
  it("binds the stage revision and question, sends credentials only to the API, and returns a scanner-ready reference", async () => {
    const storage = vi.fn().mockResolvedValue({ ok: true }); vi.stubGlobal("fetch", storage);
    vi.mocked(memberRequest).mockResolvedValueOnce(asset).mockResolvedValueOnce({ asset_id: 91, state: "uploaded" })
      .mockResolvedValueOnce({ ...asset, sha256: "a".repeat(64), state: "ready", filename: "private.pdf" });
    const result = await uploadPrivateFile(path, new File(["evidence"], "private.pdf", { type: "application/pdf" }), {
      expected_version: 3, expected_response_version: 2, question_id: "supporting-file",
    }, new AbortController().signal);
    expect(result).toEqual({ asset_id: 91, generation: 2, sha256: "a".repeat(64), filename: "private.pdf" });
    const create = vi.mocked(memberRequest).mock.calls[0][1]!;
    expect(JSON.parse(create.body as string)).toEqual({ operation_id: (create.headers as Record<string, string>)["Idempotency-Key"],
      expected_version: 3, expected_response_version: 2, question_id: "supporting-file", filename: "private.pdf", mime: "application/pdf", size_bytes: 8 });
    expect(create.cache).toBe("no-store");
    const posted = storage.mock.calls[0][1];
    expect(posted.credentials).toBe("omit"); expect(posted.headers).toBeUndefined();
    expect((posted.body as FormData).get("key")).toBe("staging/opaque");
    expect(JSON.parse(vi.mocked(memberRequest).mock.calls[1][1]!.body as string)).toMatchObject({ expected_version: 1, generation: 2 });
  });
  it("matches the closed receipt upload contract and infers HEIC for an empty browser MIME", async () => {
    const storage = vi.fn().mockResolvedValue({ ok: true }); vi.stubGlobal("fetch", storage);
    vi.mocked(memberRequest).mockResolvedValueOnce({ ...asset, version: undefined }).mockResolvedValueOnce(asset)
      .mockResolvedValueOnce({ asset_id: 91, state: "uploaded" })
      .mockResolvedValueOnce({ ...asset, state: "ready", sha256: "b".repeat(64) });
    await uploadPrivateFile(path, new File(["evidence"], "receipt.HEIC"), { claim_uuid: "claim" }, new AbortController().signal);
    const call = vi.mocked(memberRequest).mock.calls[0][1]!;
    expect(JSON.parse(call.body as string)).toEqual({ operation_id: (call.headers as Record<string, string>)["Idempotency-Key"],
      expected_version: 0, claim_uuid: "claim", question_id: "receipt", filename: "receipt.HEIC", bytes: 8, mime: "image/heic" });
    expect((storage.mock.calls[0][1].body as FormData).get("file")).toMatchObject({ type: "image/heic" });
    expect(JSON.parse(vi.mocked(memberRequest).mock.calls[2][1]!.body as string)).toMatchObject({ expected_version: 1 });
  });
  it("opens an inline stage draft before requesting an upload reservation", async () => {
    vi.mocked(memberRequest).mockResolvedValueOnce({ response_id: null, stage_form_version: 6 })
      .mockResolvedValueOnce({ version: 2, response_version: 3 });
    await expect(prepareInlineUpload(path, { creation_operation_id: "outer" }, new AbortController().signal))
      .resolves.toEqual({ expected_version: 2, expected_response_version: 3 });
    expect(vi.mocked(memberRequest).mock.calls[1][0]).toBe(path.replace("files/", "draft/"));
    expect(JSON.parse(vi.mocked(memberRequest).mock.calls[1][1]!.body as string))
      .toMatchObject({ expected_version: 6, creation_operation_id: "outer" });
  });
  it.each([
    ["receipt.heif", "image/heif", "image/heic"],
    ["receipt.heif", "", "image/heic"],
    ["receipt.jpg", "image/jpg", "image/jpeg"],
  ])("binds the canonical MIME for %s with browser type %s", async (filename, type, mime) => {
    const storage = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", storage);
    vi.mocked(memberRequest).mockResolvedValueOnce(asset).mockResolvedValueOnce({ state: "uploaded" })
      .mockResolvedValueOnce({ ...asset, state: "ready", sha256: "a".repeat(64) });
    await expect(uploadPrivateFile(path, new File(["bytes"], filename, { type }), { claim_uuid: "claim" },
      new AbortController().signal)).resolves.toMatchObject({ asset_id: 91 });
    expect(JSON.parse(String(vi.mocked(memberRequest).mock.calls[0][1]?.body))).toMatchObject({ mime, filename });
    expect((storage.mock.calls[0][1].body as FormData).get("file")).toMatchObject({ type: mime });
  });
  it("refuses a presigned destination outside the storage allowlist without sending the file", async () => {
    const storage = vi.fn().mockResolvedValue({ ok: true }); vi.stubGlobal("fetch", storage);
    vi.mocked(memberRequest).mockResolvedValueOnce({ ...asset, upload: { ...asset.upload!, url: "https://attacker.example.test/drop" } });
    await expect(uploadPrivateFile(path, new File(["x"], "x.pdf"), { claim_uuid: "claim" }, new AbortController().signal))
      .rejects.toThrow("Upload unavailable");
    expect(storage).not.toHaveBeenCalled();
  });
  it("never returns a reference for failed scanning or an invalid trusted hash", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    for (const terminal of [{ state: "failed", sha256: "" }, { state: "ready", sha256: "bad" }]) {
      vi.mocked(memberRequest).mockResolvedValueOnce(asset).mockResolvedValueOnce({ state: "uploaded" })
        .mockResolvedValueOnce({ ...asset, ...terminal });
      await expect(uploadPrivateFile(path, new File(["x"], "x.pdf"), { claim_uuid: "claim" }, new AbortController().signal)).rejects.toThrow();
    }
  });
  it("polls scanner status before enabling attachment and aborts unfinished work", async () => {
    vi.useFakeTimers(); vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    vi.mocked(memberRequest).mockResolvedValueOnce(asset).mockResolvedValueOnce({ state: "uploaded" })
      .mockResolvedValueOnce({ ...asset, state: "validating" })
      .mockResolvedValueOnce({ ...asset, state: "ready", sha256: "b".repeat(64) });
    const promise = uploadPrivateFile(path, new File(["x"], "x.pdf"), { claim_uuid: "claim" }, new AbortController().signal);
    // Attach the expectation before the clock moves, so an early refusal fails this test instead of escaping as unhandled.
    const ready = expect(promise).resolves.toMatchObject({ generation: 2, sha256: "b".repeat(64) });
    await vi.advanceTimersByTimeAsync(1000);
    await ready;
    vi.mocked(memberRequest).mockResolvedValueOnce(asset).mockResolvedValueOnce({ state: "uploaded" })
      .mockResolvedValueOnce({ ...asset, state: "validating" });
    const controller = new AbortController();
    const pending = uploadPrivateFile(path, new File(["x"], "x.pdf"), { claim_uuid: "claim" }, controller.signal);
    const refused = expect(pending).rejects.toThrow(/cancelled/);
    await vi.advanceTimersByTimeAsync(0); controller.abort(); await refused;
  });
});
