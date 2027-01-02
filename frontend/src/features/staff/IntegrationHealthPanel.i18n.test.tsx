import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { IntegrationHealthPanel } from "./IntegrationHealthPanel";
import type { Makerspace } from "./StaffPanels";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
const at = new Date(Date.now() - 5 * 60_000).toISOString();

it("P7-F3: health states, room failure counts and the push failure line are translated messages", async () => {
  staffRequest.mockResolvedValue({
    status: "warn",
    email: { status: "ok", total: 0, pending: 0, sent: 0, failed: 0, stalled: 0, last_failure: null },
    deliveries_by_stream: { status: "ok" }, smtp: { status: "ok", configured: true }, telegram: { status: "ok", configured: false },
    native_push: { status: "warn", configured: true, enabled: true, failed: 1, last_failure: { error: "", at } },
    chat_destinations: { status: "warn", destinations: [{ id: 1, channel: "slack", label: "Desk", is_active: true, configured: true,
      last_sent_at: at, failed: 3, last_failure: { error: "", at } }], legacy_deliveries: {} },
    worker: { status: "ok", broker_configured: true, eager: false, last_seen: at, stale: false },
  });
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Warning")]: "Avertissement",
    [generateMessageId("{failedCount, plural, one {# failed} other {# failed}}")]: "{failedCount, plural, one {# échec} other {# échecs}}",
    [generateMessageId("no detail")]: "aucun détail",
    [generateMessageId("Last delivery failed: {error} - {when}")]: "Dernier envoi échoué : {error} - {when}",
    [generateMessageId("No error detail.")]: "Aucun détail.",
  } });
  try {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
      <IntegrationHealthPanel makerspace={{ id: 7, slug: "demo", name: "Demo" } as Makerspace} /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText("3 échecs")).toBeInTheDocument();
    expect(screen.getAllByText("Avertissement").length).toBeGreaterThan(0);
    expect(screen.queryByText("Warn")).toBeNull();
    expect(screen.getByText(/aucun détail/)).toBeInTheDocument();
    expect(screen.getByText(/^Dernier envoi échoué : Aucun détail\. - /)).toBeInTheDocument();
  } finally { i18n.activate(locale); }
});
