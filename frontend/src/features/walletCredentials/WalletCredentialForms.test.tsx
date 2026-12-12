import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fileToBase64, walletCredentialsApi } from "./api";
import { AppleCredentialForm, GoogleCredentialForm } from "./WalletCredentialForms";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

describe("AppleCredentialForm", () => {
  it("stays disabled until both IDs and the certificate are given, then sends the PEM set", () => {
    const onSubmit = vi.fn();
    render(<AppleCredentialForm pending={false} onSubmit={onSubmit} />);
    fireEvent.click(screen.getByRole("radio", { name: "PEM text" }));
    const save = screen.getByRole("button", { name: "Save Apple credentials" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Pass Type ID"), { target: { value: "pass.org.example" } });
    fireEvent.change(screen.getByLabelText("Team ID"), { target: { value: "TEAM123" } });
    fireEvent.change(screen.getByLabelText("Certificate (PEM)"), { target: { value: "CERT" } });
    fireEvent.change(screen.getByLabelText("Private key (PEM)"), { target: { value: "KEY" } });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Apple WWDR intermediate certificate (PEM)"), { target: { value: "WWDR" } });
    expect(save).toBeEnabled();
    fireEvent.click(save);
    expect(onSubmit).toHaveBeenCalledWith({ apple_pass_type_id: "pass.org.example", apple_team_id: "TEAM123",
      apple_cert_pem: "CERT", apple_key_pem: "KEY", apple_key_passphrase: "", apple_wwdr_pem: "WWDR" });
  });

  it("sends the .p12 as base64 with its password and not the PEM fields", async () => {
    const onSubmit = vi.fn();
    render(<AppleCredentialForm pending={false} onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Pass Type ID"), { target: { value: "pass.org.example" } });
    fireEvent.change(screen.getByLabelText("Team ID"), { target: { value: "TEAM123" } });
    fireEvent.change(screen.getByLabelText(".p12 password"), { target: { value: "secret" } });
    const save = screen.getByRole("button", { name: "Save Apple credentials" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Pass Type ID certificate (.p12)"), { target: { files: [new File(["abc"], "pass.p12")] } });
    await waitFor(() => expect(save).toBeEnabled());
    fireEvent.click(save);
    expect(onSubmit).toHaveBeenCalledWith({ apple_pass_type_id: "pass.org.example", apple_team_id: "TEAM123",
      apple_p12: btoa("abc"), apple_p12_password: "secret" });
  });

  it("shows Saving and disables the button while a save is pending", () => {
    render(<AppleCredentialForm pending onSubmit={vi.fn()} />);
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
  });
});

describe("GoogleCredentialForm", () => {
  it("needs an issuer and a loaded key file before it can save", async () => {
    const onSubmit = vi.fn();
    render(<GoogleCredentialForm pending={false} onSubmit={onSubmit} />);
    const save = screen.getByRole("button", { name: "Save Google credentials" });
    fireEvent.change(screen.getByLabelText("Issuer ID"), { target: { value: "3388" } });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Service-account key file (JSON)"), { target: { files: [new File(['{"k":1}'], "key.json")] } });
    expect(await screen.findByText("Key file loaded. It is sent once and never shown again.")).toBeVisible();
    fireEvent.click(save);
    expect(onSubmit).toHaveBeenCalledWith({ google_issuer_id: "3388", google_class_prefix: "", google_service_account: '{"k":1}' });
  });
});

describe("wallet credentials api", () => {
  beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({}); });

  it("addresses the space or the platform by scope and PATCHes only on save", async () => {
    await walletCredentialsApi.read({ kind: "space", makerspaceId: 9 });
    await walletCredentialsApi.read({ kind: "platform" });
    await walletCredentialsApi.save({ kind: "space", makerspaceId: 9 }, { clear_apple: true });
    expect(api.staffRequest).toHaveBeenNthCalledWith(1, "/admin/makerspaces/9/wallet-credentials");
    expect(api.staffRequest).toHaveBeenNthCalledWith(2, "/admin/platform/wallet-credentials");
    expect(api.staffRequest).toHaveBeenNthCalledWith(3, "/admin/makerspaces/9/wallet-credentials", { method: "PATCH", body: JSON.stringify({ clear_apple: true }) });
  });

  it("encodes a file larger than one chunk without corrupting it", async () => {
    const bytes = new Uint8Array(0x8000 * 2 + 5).map((_, index) => index % 251);
    const encoded = await fileToBase64(new File([bytes], "big.p12"));
    const decoded = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
    expect(decoded.length).toBe(bytes.length);
    expect(decoded[0x8000 + 3]).toBe(bytes[0x8000 + 3]);
  });
});

it("clears the previous Google key when its replacement cannot be read", async () => {
  const submit = vi.fn();
  render(<GoogleCredentialForm pending={false} onSubmit={submit} />);
  fireEvent.change(screen.getByLabelText("Issuer ID"), { target: { value: "3388" } });
  const fileInput = screen.getByLabelText("Service-account key file (JSON)");
  const first = new File(["{}"], "first.json");
  Object.defineProperty(first, "text", { value: () => Promise.resolve("{}") });
  fireEvent.change(fileInput, { target: { files: [first] } });
  expect(await screen.findByText("Key file loaded. It is sent once and never shown again.")).toBeVisible();
  const failed = new File([], "failed.json");
  let rejectFile!: (error: Error) => void;
  Object.defineProperty(failed, "text", { value: () => new Promise((_resolve, reject) => { rejectFile = reject; }) });
  fireEvent.change(fileInput, { target: { files: [failed] } });
  expect(screen.getByText("Reading the credential file…")).toHaveAttribute("role", "status");
  const save = screen.getByRole("button", { name: "Save Google credentials" });
  expect(save).toBeDisabled();
  rejectFile(new Error("Unreadable"));
  expect(await screen.findByText("The credential file couldn't be read.")).toBeVisible();
  fireEvent.submit(screen.getByRole("form", { name: "Google Wallet credentials" }));
  expect(submit).not.toHaveBeenCalled();
});

it("uses the design system code class for pasted certificates", () => {
  render(<AppleCredentialForm pending={false} onSubmit={vi.fn()} />);
  fireEvent.click(screen.getByRole("radio", { name: "PEM text" }));
  expect(screen.getByRole("textbox", { name: "Certificate (PEM)" })).toHaveClass("code-text");
});
