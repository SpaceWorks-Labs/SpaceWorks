import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { PlatformAnalyticsPanels, platformChartRows } from "./PlatformAnalyticsPanels";

// line-web-02-r7 F3: the chart series names were raw English, and the loader lowercased a translated title into "Loading {0}…".
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual("../../lib/api"), staffRequest }));
vi.mock("./PlatformChannelUsage", () => ({ PlatformChannelUsage: () => null }));
vi.mock("./PlatformSpaceComparison", () => ({ PlatformSpaceComparison: () => null }));
vi.mock("./PlatformReportGroups", () => ({ PlatformReportGroups: () => null }));
vi.mock("./PlatformAnalyticsPicker", () => ({ PlatformAnalyticsPicker: () => null }));

afterEach(cleanup);

function inGerman(messages: Record<string, string>, check: () => void) {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "de", messages: Object.fromEntries(Object.entries(messages).map(([id, text]) => [generateMessageId(id), text])) });
  try { check(); } finally { i18n.activate(locale); }
}

it("translates the deployment row and the unnamed makerspace row", () => {
  inGerman({ "Deployment": "Bereitstellung", "Makerspace #{makerspaceId}": "Makerspace Nr. {makerspaceId}" }, () => {
    expect(platformChartRows([{ makerspace_id: null }, { makerspace_id: 12 }]).map(row => row.makerspace))
      .toEqual(["Bereitstellung", "Makerspace Nr. 12"]);
  });
});

it("names each report's loader with its own whole message", () => {
  staffRequest.mockReturnValue(new Promise(() => undefined));
  inGerman({ "Loading platform services…": "Plattformdienste werden geladen…", "Loading platform usage…": "Plattformnutzung wird geladen…" }, () => {
    render(<QueryClientProvider client={new QueryClient()}><PlatformAnalyticsPanels /></QueryClientProvider>);
    expect(screen.getByRole("status", { name: "Plattformdienste werden geladen…" })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "Plattformnutzung wird geladen…" })).toBeInTheDocument();
  });
});
