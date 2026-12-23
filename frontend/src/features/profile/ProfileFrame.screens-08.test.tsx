import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import { clearAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { ProfileFrame } from "./PublicProfilePage";

const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ProfileFrame state={{ status: "ready" }}><p>Profile</p></ProfileFrame></MemoryRouter></QueryClientProvider>);
afterEach(() => clearAccessToken("person"));

it("offers a signed-in person their account, not Sign in (screens-08 F23)", () => {
  setAccessToken(`header.${btoa(JSON.stringify({ user_id: 7, sid: "s", surface: "person" }))}.signature`, "person");
  show();
  expect(screen.getAllByRole("link", { name: "My account" })[0]).toHaveAttribute("href", "/member");
  expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
});

it("still offers Sign in to a visitor", () => {
  show();
  expect(screen.getAllByRole("link", { name: "Sign in" })[0]).toHaveAttribute("href", "/member");
});
