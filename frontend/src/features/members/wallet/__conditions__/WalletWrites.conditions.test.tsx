import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { getAccessToken, memberRequest, memberRequestBlob, StructuredApiError } from "../../../../lib/api";
import { NetworkError } from "../../../../lib/api/errors";
import type { CardSettings, MyCard } from "../api";
import { CardHolderSettings } from "../CardHolderSettings";
import { InviteAcceptPage } from "../InviteAcceptPage";
import { WalletPage } from "../WalletPage";

vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(),
  getAccessToken: vi.fn<typeof getAccessToken>(), memberRequest: vi.fn<typeof memberRequest>(),
  memberRequestBlob: vi.fn<typeof memberRequestBlob>(),
}));
vi.mock("../CardPhotoSection", () => ({ CardPhotoSection: () => null }));

const card: MyCard = { id: 9, kind: "programme_card", makerspace_id: 2, issuer: "Makers Guild", title: "Student ID",
  name: "Priya Raman", number: "ID-0001", label: "Student", valid_until: "", status: "valid", has_back: false,
  check_url: "", photo_request_open: false, wallet_platforms: ["google"], email_available: true, qr_image: null,
  photo_set: false, photo_cleanup_available: false, photo_aspect: 0.8 };
const settings: CardSettings = { verify_show_name: false, verify_show_photo: false, public_check_on: true,
  extras_opted_in: false, blood_group: "", emergency_contact_name: "", emergency_contact_phone: "", email_format: "pdf" };
const base = "/member/cards/programme_card/9";
const request = vi.mocked(memberRequest);
const blob = vi.mocked(memberRequestBlob);
const permission = new StructuredApiError(403, { code: "permission_denied", detail: "This action is unavailable for your card." });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/member/cards/accept?invite=test&card=9"]}>
    {node}
  </MemoryRouter></QueryClientProvider>);
  return client;
}

beforeEach(() => {
  vi.mocked(getAccessToken).mockReturnValue("session");
  request.mockReset();
  blob.mockReset();
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

it("cancels link rotation without sending a write, then confirms and retries an outage", async () => {
  const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "Check links are unavailable." });
  request.mockResolvedValueOnce(settings).mockRejectedValueOnce(outage).mockResolvedValueOnce({ check_url: "/verify/c/new" });
  const client = mount(<CardHolderSettings card={card} />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const launch = await screen.findByRole("button", { name: "Make a new check link" });
  fireEvent.click(launch);
  let dialog = screen.getByRole("dialog", { name: "Make a new check link?" });
  expect(dialog).toHaveAccessibleDescription("A new link stops the old QR on printed cards from working.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls).toEqual([[`${base}/settings`]]);
  fireEvent.click(launch);
  dialog = screen.getByRole("dialog", { name: "Make a new check link?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Make a new check link" }));
  expect(await within(dialog).findByText("Check links are unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  const rotated = await screen.findByRole("button", { name: "New link made — reprint your card" });
  expect(rotated).toBeVisible();
  expect(request.mock.calls.slice(1)).toEqual(Array.from({ length: 2 }, () => [`${base}/rotate-link`, { method: "POST" }]));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "cards"] });
  request.mockRejectedValueOnce(permission);
  fireEvent.click(rotated);
  dialog = screen.getByRole("dialog", { name: "Make a new check link?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Make a new check link" }));
  expect(await within(dialog).findByText("This action is unavailable for your card.")).toBeVisible();
  expect(client.getMutationCache().getAll()[2].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
});

it.each([
  ["card settings", <CardHolderSettings card={card} />, "Save", `${base}/settings`, { method: "PATCH", body: JSON.stringify({
    verify_show_name: false, verify_show_photo: false, extras_opted_in: false, blood_group: "", emergency_contact_name: "",
    emergency_contact_phone: "", email_format: "pdf",
  }) }],
  ["email", <WalletPage />, "Email me my card", `${base}/email`, { method: "POST" }],
  ["wallet pass", <WalletPage />, "Save to Google Wallet", `${base}/wallet/google`, { method: "POST" }],
  ["invitation", <InviteAcceptPage />, "Accept the invite", "/member/id-programme-invites/accept",
    { method: "POST", body: '{"card":9,"invite":"test"}' }],
] as const)("retries a network outage and withholds Retry on a 403 for %s", async (_name, ui, button, path, init) => {
  const outage = new NetworkError();
  let writes = 0;
  request.mockImplementation(async (url, options) => {
    if (options?.method) throw ++writes === 1 ? outage : permission;
    if (url === "/auth/me") return { id: 1 };
    if (url === "/member/cards") return [card];
    if (url === `${base}/settings`) return settings;
    throw new Error(`Unexpected read ${url}`);
  });
  const client = mount(ui);
  const submit = await screen.findByRole("button", { name: button });
  await waitFor(() => { expect(submit).toBeEnabled(); expect(submit).not.toHaveAttribute("aria-disabled"); });
  fireEvent.click(submit);
  expect(await screen.findByText("We couldn't reach the server. Check your connection, then try again.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("This action is unavailable for your card.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(request.mock.calls.filter(([, options]) => options?.method)).toEqual([[path, init], [path, init]]);
});

it("keeps revoked downloads hidden and retries the originally chosen format on an outage", async () => {
  request.mockImplementation(async url => url === "/auth/me" ? { id: 1 } : [card, { ...card, id: 10, status: "revoked", title: "Old ID" }]);
  const outage = new StructuredApiError(503, { code: "service_unavailable", detail: "Card files are unavailable." });
  blob.mockRejectedValueOnce(outage).mockRejectedValueOnce(permission);
  const client = mount(<WalletPage />);
  const active = await screen.findByRole("region", { name: "Student ID, Makers Guild" });
  const old = screen.getByRole("region", { name: "Old ID, Makers Guild" });
  expect(within(old).queryByRole("button", { name: "Download PDF" })).not.toBeInTheDocument();
  fireEvent.click(within(active).getByRole("button", { name: "Download PNG" }));
  expect(await within(active).findByText("Card files are unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(within(active).getByRole("button", { name: "Retry" }));
  expect(await within(active).findByText("This action is unavailable for your card.")).toBeVisible();
  expect(client.getMutationCache().getAll()[1].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(within(active).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(blob.mock.calls).toEqual([[`${base}/download?format=png`], [`${base}/download?format=png`]]);
});

it("downloads PDF and PNG with the card number and leaves wallet queries intact", async () => {
  request.mockImplementation(async url => url === "/auth/me" ? { id: 1 } : [card]);
  const file = new Blob(["card"]);
  blob.mockResolvedValue(file);
  const createObjectURL = vi.fn<typeof URL.createObjectURL>().mockReturnValue("blob:wallet-card");
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = vi.fn<typeof URL.revokeObjectURL>();
  });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
  const client = mount(<WalletPage />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const pdf = await screen.findByRole("button", { name: "Download PDF" });
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(pdf); await vi.advanceTimersByTimeAsync(1000); });
  expect(names).toEqual(["ID-0001.pdf"]);
  const png = screen.getByRole("button", { name: "Download PNG" });
  expect(png).toBeEnabled();
  await act(async () => { fireEvent.click(png); await vi.advanceTimersByTimeAsync(1000); });
  expect(names).toEqual(["ID-0001.pdf", "ID-0001.png"]);
  expect(blob.mock.calls).toEqual([[`${base}/download?format=pdf`], [`${base}/download?format=png`]]);
  expect(createObjectURL.mock.calls).toEqual([[file], [file]]);
  expect(invalidate).not.toHaveBeenCalled();
  expect(client.getQueryData(["member", "cards"])).toEqual([card]);
});
