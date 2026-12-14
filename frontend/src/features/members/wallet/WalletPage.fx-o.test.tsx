import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { expect, it, vi } from "vitest";
import { WalletPage } from "./WalletPage";

vi.mock("../../help/PageHelp", () => ({ PageHelp: () => null }));
vi.mock("./api", () => ({
  useMemberIdentity: () => ({ identity: { data: { id: 4 } } }),
  useMyCards: () => ({ data: [{ id: 9, kind: "staff_card", title: "Library card", issuer: "Forge",
    name: "Alex", number: "F-9", status: "valid", wallet_platforms: ["apple"] }] }),
  useEmailMyCard: () => ({}), useWalletPass: () => ({}), downloadMyCard: vi.fn(),
}));

it("translates the wallet status and action in the active locale at render time", () => {
  const before = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: {
    [generateMessageId("Valid")]: "Valide",
    [generateMessageId("Add to Apple Wallet")]: "Ajouter à Apple Wallet",
  } });
  try {
    render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><WalletPage /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByText("Valide")).toBeVisible();
    expect(screen.getByRole("button", { name: "Ajouter à Apple Wallet" })).toBeVisible();
  } finally { i18n.activate(before); }
});
