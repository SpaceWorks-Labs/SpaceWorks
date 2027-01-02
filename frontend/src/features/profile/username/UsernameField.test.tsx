import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { UsernameField } from "./UsernameField";

vi.mock("./usernameApi", () => ({
  useUsernameAvailability: () => "available",
  useUsernameSuggestion: () => ({ data: "ada-maker" }),
}));

it("does not resend a suggestion on each render of a controlled username field", () => {
  const changed = vi.fn();
  function Editor({ title }: { title: string }) {
    const [value, setValue] = useState("");
    return <><h1>{title}</h1><UsernameField id="profile-username" value={value} onChange={next => {
      changed(next);
      setValue(next);
    }} /></>;
  }
  const { rerender } = render(<Editor title="Profile" />);
  const username = screen.getByRole("textbox", { name: "Username" });
  expect(username).toHaveValue("ada-maker");
  rerender(<Editor title="Edit profile" />);
  expect(changed.mock.calls).toEqual([["ada-maker"]]);
  fireEvent.change(username, { target: { value: "ada-studio" } });
  rerender(<Editor title="Public profile" />);
  expect(username).toHaveValue("ada-studio");
  expect(changed.mock.calls).toEqual([["ada-maker"], ["ada-studio"]]);
});
