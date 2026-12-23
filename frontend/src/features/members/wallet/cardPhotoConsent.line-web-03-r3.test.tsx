import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// line-web-03-r3 F3 (decision 2099): the wallet holder photo shows the versioned consent text and every finalise
// records its version and the language it was shown in, for member cards and for event/programme cards alike.
const api = vi.hoisted(() => ({ memberRequest: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api")), ...api }));
const storage = vi.hoisted(() => ({ uploadToStorage: vi.fn() }));
vi.mock("../../../lib/storageUpload", () => storage);

import { uploadCardPhoto, type MyCard } from "./api";
import { CardPhotoSection } from "./CardPhotoSection";

const card = (kind: MyCard["kind"]): MyCard => ({ kind, id: 9, makerspace_id: 2, issuer: "Makers", title: "Card",
  name: "Priya", number: "1", label: "Card", valid_until: "", status: "valid", has_back: false, check_url: "",
  photo_request_open: false, wallet_platforms: [], email_available: false, qr_image: null, photo_set: false,
  photo_cleanup_available: false, photo_aspect: 0.8 });
const finalised = () => api.memberRequest.mock.calls.filter(([, init]) => init?.method === "PUT")
  .map(([path, init]) => [path, JSON.parse(String(init.body))]);

beforeEach(() => {
  api.memberRequest.mockReset();
  api.memberRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { object_key: "staged/key", content_type: "image/jpeg", url: "https://storage.test/put", method: "PUT", headers: {} }
    : {});
  storage.uploadToStorage.mockReset().mockResolvedValue({ ok: true, status: 200 });
});

describe("wallet card photo consent record", () => {
  it("sends the version and language for an event card", async () => {
    await uploadCardPhoto(card("event_card"), new Blob(["x"], { type: "image/jpeg" }));
    expect(finalised()).toEqual([["/member/cards/event_card/9/photo",
      { object_key: "staged/key", consent: true, consent_version: "2026-12", consent_locale: "en" }]]);
  });

  it("sends the version and language for a member card", async () => {
    await uploadCardPhoto(card("member_card"), new Blob(["x"], { type: "image/jpeg" }));
    const [[path, body]] = finalised();
    expect(path).toBe("/member/makerspaces/2/member-card/photo");
    expect(body).toMatchObject({ consent: true, consent_version: "2026-12", consent_locale: "en" });
  });

  it("shows the versioned wallet consent text", () => {
    render(<QueryClientProvider client={new QueryClient()}><CardPhotoSection card={card("event_card")} /></QueryClientProvider>);
    expect(screen.getByRole("checkbox", { name: "I agree my photo is stored privately and printed on this card." })).toBeInTheDocument();
  });
});
