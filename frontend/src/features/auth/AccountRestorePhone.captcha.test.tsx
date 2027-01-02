import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): restoring by phone starts at phone/login/start, a CAPTCHA route. A refusal
// asking for the check used to print "Confirm you're a person to continue." with no check to complete.
const { publicV1Request } = vi.hoisted(() => ({ publicV1Request: vi.fn() }));
vi.mock("../../lib/api", () => ({ publicV1Request }));

import { apiError } from "../../lib/api/errors";
import { AccountRestorePhone } from "./AccountRestorePhone";

beforeEach(() => publicV1Request.mockReset());

it("shows the person check and keeps the number when the code request asks for it", async () => {
  publicV1Request.mockRejectedValueOnce(apiError(400, { code: "captcha_required", detail: "Captcha required.", turnstile_site_key: "k", turnstile_action: "code" }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}><AccountRestorePhone footer={null} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Phone number"), { target: { value: "+447700900123" } });
  fireEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(await screen.findByRole("group", { name: "Confirm you're a person" })).toBeInTheDocument();
  expect(screen.queryByText("Confirm you're a person to continue.")).toBeNull();
  expect(screen.getByLabelText("Phone number")).toHaveValue("+447700900123");
});
