import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi, afterEach } from "vitest";

import { DelightProvider } from "../../../components/delight/DelightProvider";
import { getAccessToken, memberRequest, memberRequestBlob, StructuredApiError } from "../../../lib/api";
import type { CardSettings, MyCard } from "./api";
import { CardHolderSettings } from "./CardHolderSettings";
import { HolographicCard } from "./HolographicCard";
import { InviteAcceptPage } from "./InviteAcceptPage";
import { WalletPage } from "./WalletPage";
import { wokuOff, wokuOn, wokus } from "../../../test/woku";

vi.mock("../../../lib/api", async (original) => ({ ...await original<typeof import("../../../lib/api")>(),
  getAccessToken: vi.fn(), memberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("./CardPhotoSection", () => ({ CardPhotoSection: () => null }));

const card: MyCard = { id: 9, kind: "programme_card", makerspace_id: 2, issuer: "Makers Guild", title: "Student ID",
  name: "Priya Raman", number: "ID-0001", label: "Student", valid_until: "", status: "valid", has_back: false,
  check_url: "", photo_request_open: false, wallet_platforms: [], email_available: false, qr_image: null,
  photo_set: false, photo_cleanup_available: false, photo_aspect: 0.8 };
const settings: CardSettings = { verify_show_name: false, verify_show_photo: false, public_check_on: true,
  extras_opted_in: false, blood_group: "", emergency_contact_name: "", emergency_contact_phone: "", email_format: "pdf" };
const request = vi.mocked(memberRequest);
const blob = vi.mocked(memberRequestBlob);
const identityKey = ["member", "cards-account"];
const path = "/member/cards/programme_card/9";

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={["/member/cards/accept?invite=test&card=9"]}>{node}</MemoryRouter>
  </QueryClientProvider>) };
}

afterEach(wokuOff);

beforeEach(() => {
  vi.mocked(getAccessToken).mockReturnValue("session");
  request.mockReset();
  blob.mockReset();
});

it.each([
  ["wallet", <WalletPage />],
  ["invite acceptance", <InviteAcceptPage />],
] as const)("renders and retries a non-401 identity outage on %s", async (screenName, component) => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Account details are unavailable." }))
    .mockResolvedValueOnce({ id: 1 }).mockResolvedValueOnce([]);
  wokuOn();
  const { client } = mount(component);
  expect(await screen.findByText("Account details are unavailable.")).toBeVisible();
  expect(client.getQueryState(identityKey)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  expect(request).toHaveBeenCalledExactlyOnceWith("/auth/me");
  if (screenName === "invite acceptance") {
    expect(screen.getByRole("button", { name: "Accept the invite" })).toHaveAttribute("aria-disabled", "true");
  }
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  if (screenName === "wallet") {
    expect(await screen.findByText("No cards yet. A card appears here once a space, programme or event issues one to you.")).toBeVisible();
    expect(wokus()).toEqual(["nothing-here"]);
  } else {
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Accept the invite" })).toBeEnabled();
      expect(screen.getByRole("button", { name: "Accept the invite" })).not.toHaveAttribute("aria-disabled");
    });
  }
});

it("guards both wallet downloads and shows the exact download refusal", async () => {
  request.mockResolvedValueOnce({ id: 1 }).mockResolvedValueOnce([card]);
  let rejectDownload!: (error: unknown) => void;
  blob.mockImplementationOnce(() => new Promise((_resolve, reject) => { rejectDownload = reject; }));
  const { client } = mount(<WalletPage />);
  expect(await screen.findByText("No end date")).toBeVisible();
  const pdf = screen.getByRole("button", { name: "Download PDF" });
  const png = screen.getByRole("button", { name: "Download PNG" });
  fireEvent.click(pdf);
  await waitFor(() => expect(pdf).toBeDisabled());
  expect(png).toBeDisabled();
  fireEvent.click(png);
  expect(blob).toHaveBeenCalledExactlyOnceWith(path + "/download?format=pdf");
  rejectDownload(new StructuredApiError(403, { code: "permission_denied", detail: "You cannot download this card." }));
  expect(await screen.findByText("You cannot download this card.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(pdf).toBeEnabled();
});

it("requires confirmation to rotate a check link and shows the refusal inside the dialog", async () => {
  request.mockResolvedValueOnce(settings).mockRejectedValueOnce(
    new StructuredApiError(403, { code: "permission_denied", detail: "You cannot make a new check link." }));
  const { client } = mount(<CardHolderSettings card={card} />);
  const trigger = await screen.findByRole("button", { name: "Make a new check link" });
  trigger.focus();
  fireEvent.click(trigger);
  expect(request).toHaveBeenCalledExactlyOnceWith(path + "/settings");
  const dialog = screen.getByRole("dialog", { name: "Make a new check link?" });
  expect(dialog).toHaveAccessibleDescription("A new link stops the old QR on printed cards from working.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Make a new check link" }));
  expect(await within(dialog).findByText("You cannot make a new check link.")).toBeVisible();
  expect(request).toHaveBeenLastCalledWith(path + "/rotate-link", { method: "POST" });
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(trigger).toHaveFocus());
});

it("removes the permission-granted deviceorientation listener on unmount", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(pointer: coarse)", addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
  const ask = vi.fn().mockResolvedValue("granted");
  vi.stubGlobal("DeviceOrientationEvent", { requestPermission: ask });
  const add = vi.spyOn<Window, "addEventListener">(window, "addEventListener");
  const remove = vi.spyOn<Window, "removeEventListener">(window, "removeEventListener");
  request.mockImplementation(() => new Promise(() => undefined));
  const view = mount(<DelightProvider enabled><HolographicCard card={card} /></DelightProvider>);
  try {
    expect(screen.getByRole("img", { name: "Student ID for Priya Raman, front" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Tilt with your phone" }));
    await waitFor(() => expect(add.mock.calls.some(([type]) => type === "deviceorientation")).toBe(true));
    expect(ask).toHaveBeenCalledTimes(1);
    const listener = add.mock.calls.find(([type]) => type === "deviceorientation")?.[1];
    view.unmount();
    expect(remove).toHaveBeenCalledWith("deviceorientation", listener);
  } finally {
    view.unmount();
    add.mockRestore();
    remove.mockRestore();
    vi.unstubAllGlobals();
  }
});
