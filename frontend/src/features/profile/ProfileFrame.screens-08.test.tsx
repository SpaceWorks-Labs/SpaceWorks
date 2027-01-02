import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import { clearAccessToken, setAccessToken } from "../../lib/api/sessionTokens";
import { ProfileFrame } from "./PublicProfilePage";

const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ProfileFrame state={{ status: "ready" }}><p>Profile</p></ProfileFrame></MemoryRouter></QueryClientProvider>);
afterEach(() => clearAccessToken("person"));

// A fresh tab does not know whether the person is signed in, so the label must be true for both (r2 F6).
it.each([["signed in", true], ["unknown or signed out", false]])("offers Your account, never Sign in: %s (screens-08 F23)", (_name, signedIn) => {
  if (signedIn) setAccessToken(`header.${btoa(JSON.stringify({ user_id: 7, sid: "s", surface: "person" }))}.signature`, "person");
  show();
  expect(screen.getAllByRole("link", { name: "Your account" })[0]).toHaveAttribute("href", "/member");
  expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
});
