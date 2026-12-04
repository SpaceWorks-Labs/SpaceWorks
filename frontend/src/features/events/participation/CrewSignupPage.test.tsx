import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { CrewSignupPage } from "./CrewSignupPage";

vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

it("translates the member's crew state", async () => {
  vi.mocked(memberRequest).mockResolvedValue({ event_id: 4, event_title: "Showcase", starts_at: "2026-11-01T10:00:00Z",
    open: true, approval_required: true, crew: { id: 1, state: "applied", crew_role: "", show_publicly: false } });
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Waiting for review")]: "En attente de validation" } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/crew/4"]}>
    <Routes><Route path="/crew/:eventId" element={<CrewSignupPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
  try { expect(await screen.findByText("En attente de validation")).toBeVisible(); }
  finally { view.unmount(); client.clear(); i18n.activate(locale); }
});
