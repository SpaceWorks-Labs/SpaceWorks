import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { publicV1Request } from "../../lib/api";
import { CardVerifyPage } from "./CardVerifyPage";

vi.mock("../../lib/api", async original => ({
  ...await original<typeof import("../../lib/api")>(), publicV1Request: vi.fn(),
}));
vi.mock("./VerifyStaffPanel", () => ({ VerifyStaffPanel: () => null }));

it.each([
  [{ staff_card: true, label: "Staff: Technician" }, "Type de carte", "Plan"],
  [{ label: "Digital Fabrication" }, "Plan", "Type de carte"],
])("translates the status and uses the public card type for its label", async (card, label, absent) => {
  vi.mocked(publicV1Request).mockResolvedValue({ status: "valid", valid: true, issuer: { kind: "space", name: "Forge" },
    note: "", checked_at: "2026-11-01T10:00:00Z", ...card });
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Valid card")]: "Carte valide", [generateMessageId("Card type")]: "Type de carte",
  } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/verify/c/demo"]}>
    <Routes><Route path="/verify/c/:token" element={<CardVerifyPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
  try {
    expect(await screen.findByRole("heading", { name: "Carte valide" })).toBeVisible();
    expect(screen.getByText(label)).toBeVisible();
    expect(screen.getByText(card.label)).toBeVisible();
    expect(screen.queryByText(absent)).toBeNull();
  } finally { view.unmount(); client.clear(); i18n.activate(locale); }
});
