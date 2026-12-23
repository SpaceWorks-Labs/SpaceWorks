import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { StudioAssets } from "../../components/card-designer/studioAssets";

const seen = vi.hoisted(() => ({ assets: null as StudioAssets | null, setKind: null as null | ((value: string) => void), studioChange: null as null | ((doc: unknown) => void) }));
vi.mock("./eventCredentials/api", () => ({ useDesign: () => ({
  query: { data: { id: 4, artwork_id: null, own_designs: [], uses_default: false, revisions: [], event_version: 1 }, isLoading: false, isError: false, error: null },
  save: { mutate: vi.fn(), isPending: false, error: null, isSuccess: false }, preview: { mutate: vi.fn(), isPending: false, error: null } }) }));
vi.mock("./eventCredentials/certificateStudioApi", () => ({ studioDocumentOf: () => ({ layers: [] }) }));
vi.mock("./eventCredentials/certificateLayout", () => ({ certificateStudioValues: () => ({}), compileCertificateV2: (doc: unknown) => doc, LEGACY_ARTWORK: "legacy" }));
vi.mock("./eventsCertificateDesignerApi", () => ({ certificateArtworkByResource: async () => new Blob(["a"]), useUploadCertificateArtwork: () => ({ mutateAsync: vi.fn(), isPending: false, error: null }) }));
vi.mock("../../lib/api", () => ({ staffRequestBlob: async () => new Blob(["b"]) }));
vi.mock("./eventCredentials/CertificateStudio", () => ({ CertificateStudio: (props: { assets: StudioAssets; onChange: (doc: unknown) => void }) => {
  seen.assets = props.assets; seen.studioChange = props.onChange; return null; } }));
vi.mock("./eventCredentials/CertificateLibrary", () => ({ CertificateLibrary: () => null }));
vi.mock("./eventCredentials/SeedPicker", () => ({ SeedPicker: () => null }));
vi.mock("./eventCredentials/BulkCertificates", () => ({ BulkCertificates: () => null }));
vi.mock("./eventCredentials/SignatoriesPanel", () => ({ SignatoriesPanel: () => null }));
vi.mock("./eventCredentials/signatoryApi", () => ({ useSignatories: () => ({ query: { data: undefined } }) }));
vi.mock("./eventCredentials/designer/PageAndSample", () => ({
  KindPicker: ({ value, onChange }: { value: string; onChange: (value: string) => void }) => { seen.setKind = onChange; return <p>Kind: {value || "default"}</p>; },
  SampleName: () => null }));
vi.mock("@tanstack/react-query", async (original) => ({ ...(await original<typeof import("@tanstack/react-query")>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));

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
