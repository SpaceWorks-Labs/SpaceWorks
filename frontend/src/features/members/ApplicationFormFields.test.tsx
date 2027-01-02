import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest, staffRequest } from "../../lib/api";
import type { CustomAnswers, VersionedCustomFormSchema } from "../forms/customFormTypes";
import { ApplicationFileLinks } from "./ApplicationFileLinks";
import { ApplicationFormFields } from "./ApplicationFormFields";
import { openFileLink, reviewApplicationFileLink } from "./applicationFiles";

vi.mock("../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../lib/api")>()), memberRequest: vi.fn(), staffRequest: vi.fn() }));

const SCHEMA = { schema_version: 2, form_id: "join", revision: 1, questions: [
  { id: "doc", type: "file", label: "ID document", required: true, sensitive: true,
    file: { purpose: "application_form_file", max_files: 1, max_bytes_each: 5000, mime_types: ["image/png"] } },
] } as unknown as VersionedCustomFormSchema;
const SHA = "a".repeat(64);
const LINK = { url: "https://signed.test/doc", expires_in: 300, content_type: "image/png", size_bytes: 1 };

function Harness({ makerspaceId = 7, mode, onAnswers }: { makerspaceId?: number | null; mode?: "desk"; onAnswers: (answers: CustomAnswers) => void }) {
  const [answers, setAnswers] = useState<CustomAnswers>({});
  return <ApplicationFormFields makerspaceId={makerspaceId ?? undefined} mode={mode} scope={mode ? { planId: 3 } : { requestId: 55 }} schema={SCHEMA} answers={answers}
    onChange={(next) => { setAnswers(next); onAnswers(next); }} />;
}

// Presigned writes go only to the deployment's allowlisted storage origins (uploadPolicy.uploadToPresigned).
beforeEach(() => { vi.mocked(memberRequest).mockReset(); vi.mocked(staffRequest).mockReset(); vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.test"); });
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.restoreAllMocks(); });

describe("application form file questions (decision 989)", () => {
  it("presigns, puts the bytes to storage, completes, and answers with the reference only", async () => {
    vi.mocked(memberRequest)
      .mockResolvedValueOnce({ file_key: "5-" + "b".repeat(32), question_id: "doc", expected_bytes: 1, content_type: "image/png", url: "https://storage.test/put", method: "PUT", headers: { "Content-Type": "image/png" } })
      .mockResolvedValueOnce({ asset_id: 9, generation: 1, state: "ready", sha256: SHA });
    const put = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    vi.stubGlobal("fetch", put);
    const answers = vi.fn();
    render(<Harness onAnswers={answers} />);
    const file = new File(["x"], "passport.png", { type: "image/png" });
    fireEvent.change(screen.getByLabelText("ID document files"), { target: { files: [file] } });
    await waitFor(() => expect(answers).toHaveBeenCalledWith({ doc: [{ asset_id: 9, generation: 1, sha256: SHA }] }));
    expect(memberRequest).toHaveBeenNthCalledWith(1, "/member/makerspaces/7/admission/files", expect.objectContaining({ method: "POST",
      body: JSON.stringify({ question_id: "doc", size: 1, content_type: "image/png", request_id: 55 }) }));
    expect(put).toHaveBeenCalledWith("https://storage.test/put", expect.objectContaining({ method: "PUT", body: file, credentials: "omit" }));
    expect(memberRequest).toHaveBeenNthCalledWith(2, "/member/makerspaces/7/admission/files/complete", expect.objectContaining({
      method: "POST", body: JSON.stringify({ question_id: "doc", size: 1, content_type: "image/png", file_key: "5-" + "b".repeat(32), request_id: 55 }) }));
    expect(JSON.stringify(answers.mock.calls)).not.toContain("passport");
  });

  it("shows a refusal and attaches nothing when storage rejects the upload", async () => {
    vi.mocked(memberRequest).mockResolvedValueOnce({ file_key: "5-" + "b".repeat(32), question_id: "doc", expected_bytes: 1, content_type: "image/png", url: "https://storage.test/put", method: "PUT" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 403 }));
    const answers = vi.fn();
    render(<Harness onAnswers={answers} />);
    fireEvent.change(screen.getByLabelText("ID document files"), { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t upload the files");
    expect(answers).not.toHaveBeenCalled();
    expect(memberRequest).toHaveBeenCalledTimes(1);
  });

  it("lets the applicant open their own attached file through a short-lived link", async () => {
    vi.mocked(memberRequest)
      .mockResolvedValueOnce({ file_key: "5-" + "b".repeat(32), question_id: "doc", expected_bytes: 1, content_type: "image/png", url: "https://storage.test/put", method: "PUT" })
      .mockResolvedValueOnce({ asset_id: 9, generation: 1, state: "ready", sha256: SHA })
      .mockResolvedValueOnce(LINK);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200 }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<Harness onAnswers={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("ID document files"), { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
    fireEvent.click(await screen.findByRole("button", { name: "Open File 1" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(memberRequest).toHaveBeenLastCalledWith("/member/makerspaces/7/admission/files/9/link", { cache: "no-store" });
  });

  it("stages a walk-in's file through the front-desk routes and offers no reopen link", async () => {
    vi.mocked(staffRequest)
      .mockResolvedValueOnce({ file_key: "5-" + "c".repeat(32), question_id: "doc", expected_bytes: 1, content_type: "image/png", url: "https://storage.test/put", method: "PUT" })
      .mockResolvedValueOnce({ asset_id: 11, generation: 1, state: "ready", sha256: SHA });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true, status: 200 }));
    const answers = vi.fn();
    render(<Harness mode="desk" onAnswers={answers} />);
    fireEvent.change(screen.getByLabelText("ID document files"), { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
    await waitFor(() => expect(answers).toHaveBeenCalledWith({ doc: [{ asset_id: 11, generation: 1, sha256: SHA }] }));
    expect(staffRequest).toHaveBeenNthCalledWith(1, "/admin/makerspaces/7/walk-in-files", expect.objectContaining({ method: "POST" }));
    expect(staffRequest).toHaveBeenNthCalledWith(2, "/admin/makerspaces/7/walk-in-files/complete", expect.objectContaining({ method: "POST" }));
    expect(memberRequest).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /^Open / })).toBeNull();
  });

  it("says upload is unavailable when there is no space to upload to", () => {
    render(<Harness makerspaceId={null} onAnswers={vi.fn()} />);
    expect(screen.getByText("File upload is unavailable in this form context.")).toBeVisible();
    expect(screen.getByLabelText("ID document files")).toBeDisabled();
  });

  it("gives a reviewer one button per file and opens it through the review route", async () => {
    vi.mocked(staffRequest).mockResolvedValue(LINK);
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    render(<ApplicationFileLinks value={[{ asset_id: 9, generation: 1, sha256: SHA }]}
      open={async (file) => openFileLink(await reviewApplicationFileLink(12, file.asset_id))} />);
    fireEvent.click(screen.getByRole("button", { name: "Open file 1" }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    expect(staffRequest).toHaveBeenCalledWith("/admin/membership-requests/12/files/9", { cache: "no-store" });
  });

  it("tells a reviewer when a file could not be opened", async () => {
    render(<ApplicationFileLinks value={[{ asset_id: 9, generation: 1, sha256: SHA }]} open={async () => { throw new Error("gone"); }} />);
    fireEvent.click(screen.getByRole("button", { name: "Open file 1" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn’t open the file");
  });
});
