import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { render, renderHook, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { HubAccount } from "../hub/HubAccount";
import { useFragmentToken } from "./useFragmentToken";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));

afterEach(() => window.history.replaceState(null, "", "/"));

it("clears only the invitation fragment and keeps router history state", () => {
  const state = { idx: 2, key: "invite" };
  window.history.replaceState(state, "", "/hosting/invite?lang=ml#token=example");
  expect(renderHook(useFragmentToken).result.current).toBe("example");
  expect(window.location.pathname).toBe("/hosting/invite");
  expect(window.location.search).toBe("?lang=ml");
  expect(window.location.hash).toBe("");
  expect(window.history.state).toEqual(state);
});

it("does not request account data on anonymous hub pages", async () => {
  vi.mocked(memberRequest).mockClear();
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MemoryRouter><HubAccount /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByRole("link", { name: "Sign in" })).toBeVisible();
  expect(memberRequest).not.toHaveBeenCalled();
});
