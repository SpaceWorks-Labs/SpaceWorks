import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SendLinkAgain } from "./SendLinkAgain";

describe("SendLinkAgain", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks with the alert token and stops offering at the cap", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ sign_in_link: "sent", can_resend: false }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<SendLinkAgain token="alert.token" />);
    fireEvent.click(screen.getByRole("button", { name: "Send the link again" }));
    expect(await screen.findByText(/We sent a new link/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ token: "alert.token", resend_link: true });
  });
});
