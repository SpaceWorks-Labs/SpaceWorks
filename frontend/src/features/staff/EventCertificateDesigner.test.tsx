import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { StudioAssets } from "../../components/card-designer/studioAssets";

const seen = vi.hoisted(() => ({ assets: null as StudioAssets | null, setKind: null as null | ((value: string) => void), studioChange: null as null | ((doc: unknown) => void) }));
// Every mock returns the SAME objects on each render: fresh ones would re-fire the designer's effects forever.
const stable = vi.hoisted(() => {
  const idle = { mutate: () => undefined, isPending: false, error: null, isSuccess: false };
  return {
    design: { query: { data: { id: 4, artwork_id: null, own_designs: [], uses_default: false, revisions: [], event_version: 1 }, isLoading: false, isError: false, error: null },
      save: idle, preview: idle },
    doc: { layers: [] }, values: {}, upload: { mutateAsync: async () => undefined, isPending: false, error: null }, signatories: { query: { data: undefined } },
  };
});
vi.mock("./eventCredentials/api", () => ({ useDesign: () => stable.design }));
vi.mock("./eventCredentials/certificateStudioApi", () => ({ studioDocumentOf: () => stable.doc }));
vi.mock("./eventCredentials/certificateLayout", () => ({ certificateStudioValues: () => stable.values, compileCertificateV2: (doc: unknown) => doc, LEGACY_ARTWORK: "legacy" }));
vi.mock("./eventsCertificateDesignerApi", () => ({ certificateArtworkByResource: async () => new Blob(["a"]), useUploadCertificateArtwork: () => stable.upload }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequestBlob: async () => new Blob(["b"]) }));
vi.mock("./eventCredentials/CertificateStudio", () => ({ CertificateStudio: (props: { assets: StudioAssets; onChange: (doc: unknown) => void }) => {
  seen.assets = props.assets; seen.studioChange = props.onChange; return null; } }));
vi.mock("./eventCredentials/CertificateLibrary", () => ({ CertificateLibrary: () => null }));
vi.mock("./eventCredentials/SeedPicker", () => ({ SeedPicker: () => null }));
vi.mock("./eventCredentials/BulkCertificates", () => ({ BulkCertificates: () => null }));
vi.mock("./eventCredentials/SignatoriesPanel", () => ({ SignatoriesPanel: () => null }));
vi.mock("./eventCredentials/signatoryApi", () => ({ useSignatories: () => stable.signatories }));
vi.mock("./eventCredentials/designer/PageAndSample", () => ({
  KindPicker: ({ value, onChange }: { value: string; onChange: (value: string) => void }) => { seen.setKind = onChange; return <p>Kind: {value || "default"}</p>; },
  SampleName: () => null }));
vi.mock("@tanstack/react-query", async (original) => {
  const client = { invalidateQueries: () => Promise.resolve() };
  return { ...(await original<typeof import("@tanstack/react-query")>()), useQueryClient: () => client };
});

import { EventCertificateDesigner } from "./EventCertificateDesigner";
afterEach(() => { vi.restoreAllMocks(); });

it("P5-F10: artwork blob URLs given to the studio are revoked when the designer closes", async () => {
  let n = 0;
  vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:art-${++n}`);
  const revoke = vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
  const { unmount } = render(<EventCertificateDesigner makerspaceId={1} eventId={2} />);
  await act(async () => { await seen.assets!.load("res-1"); await seen.assets!.load("res-2"); });
  unmount();
  expect(revoke).toHaveBeenCalledWith("blob:art-1");
  expect(revoke).toHaveBeenCalledWith("blob:art-2");
});

it("P5-F10: switching kind with unsaved edits asks in the app's dialog, never window.confirm", () => {
  const native = vi.spyOn(window, "confirm");
  render(<EventCertificateDesigner makerspaceId={1} eventId={2} />);
  act(() => { seen.studioChange!({ layers: [1] }); });
  act(() => { seen.setKind!("attendance"); });
  expect(native).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog", { name: "Discard unsaved changes to this design?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep editing" }));
  expect(screen.getByText("Kind: default")).toBeInTheDocument();
  act(() => { seen.setKind!("attendance"); });
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard and switch" }));
  expect(screen.getByText("Kind: attendance")).toBeInTheDocument();
});
