import { afterEach, expect, it, vi } from "vitest";
import { downloadProgrammeFile } from "./StaffProjectFiles";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api/client", async original => ({ ...await original<object>(), staffFetch: request }));
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it.each([
  ["attachment; filename=download; filename*=UTF-8''Robot%20d%C3%A9mo.pdf", "Robot démo.pdf"],
  ['attachment; filename="stage-file"', "project-file-2.pdf"],
])("uses the server filename or the MIME extension", async (disposition, expected) => {
  request.mockResolvedValue(new Response("pdf", { headers: { "Content-Type": "application/pdf", "Content-Disposition": disposition } }));
  const NativeURL = URL;
  vi.stubGlobal("URL", class extends NativeURL {
    static createObjectURL = vi.fn(() => "blob:sw");
    static revokeObjectURL = vi.fn();
  });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  await downloadProgrammeFile("/admin/events/41/assets/2/download/", "project-file-2");
  expect(click.mock.contexts[0]).toHaveProperty("download", expected);
});
