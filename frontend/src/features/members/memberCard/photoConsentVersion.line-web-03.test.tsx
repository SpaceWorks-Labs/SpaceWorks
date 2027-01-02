// line-web-03-r2 F3 (decision 2099): a photo finalise records the consent text version and the language it was read in.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { i18n } from "../../../lib/i18n";

const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), ...api }));

import { CardPhotoUpload } from "./CardPhotoUpload";
import { PHOTO_CONSENT_VERSION, photoConsentRecord } from "./photoConsentVersion";

beforeEach(() => {
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://storage.example.invalid");
  api.memberRequest.mockReset();
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it("the card photo finalise carries the consent version and locale", async () => {
  api.memberRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST"
    ? { object_key: "member-cards/3/abc", content_type: "image/png", url: "https://storage.example.invalid/up", method: "PUT", headers: {} }
    : {});
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 200 })));
  render(<QueryClientProvider client={new QueryClient()}><CardPhotoUpload makerspaceId={3} photoSet={false} consentAt={null} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Choose a photo"), { target: { files: [new File(["x"], "me.png", { type: "image/png" })] } });
  fireEvent.click(screen.getByRole("checkbox", { name: /I agree to my photo being stored privately for staff/ }));
  fireEvent.click(screen.getByRole("button", { name: "Upload photo" }));
  await waitFor(() => expect(api.memberRequest.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
  const [, init] = api.memberRequest.mock.calls.find(([, call]) => call?.method === "PUT")!;
  expect(JSON.parse(String(init.body))).toEqual({ object_key: "member-cards/3/abc", content_type: "image/png", consent: true,
    consent_version: PHOTO_CONSENT_VERSION, consent_locale: "en" });
});

it("records the language the consent was shown in", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "de", messages: {} });
  try {
    expect(photoConsentRecord()).toEqual({ consent_version: PHOTO_CONSENT_VERSION, consent_locale: "de" });
  } finally { i18n.activate(locale); }
});
