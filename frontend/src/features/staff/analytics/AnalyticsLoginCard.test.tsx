import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { AnalyticsLoginCard } from "./AnalyticsLoginCard";
import type { AnalyticsConnection } from "./analyticsApi";

const connection = (narrowMaker: string) => ({
  available: true, provider: "metabase",
  login: { role: "an_login", exists: true, created_at: null, rotated_at: null, narrow_maker: narrowMaker },
  database: { host: "db", port: 5432, database: "d", schema: "s" },
}) as unknown as AnalyticsConnection;

function renderCard(narrowMaker: string) {
  return render(<QueryClientProvider client={new QueryClient()}>
    <AnalyticsLoginCard scope={{ kind: "space", makerspaceId: 7 }} connection={connection(narrowMaker)} />
  </QueryClientProvider>);
}

describe("AnalyticsLoginCard", () => {
  it("says to rotate a password set without whole-space authority", () => {
    renderCard("Asha");
    expect(screen.getByText("Rotate this login.")).toBeInTheDocument();
    expect(screen.getByText(/Asha set its password/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rotate password" })).toBeInTheDocument();
  });

  it("says nothing otherwise", () => {
    renderCard("");
    expect(screen.queryByText("Rotate this login.")).toBeNull();
  });
});
