import { spawnSync } from "node:child_process";
import { expect } from "@playwright/test";

const containers = [process.env.E2E_BACKEND_CONTAINER ?? "spaceworks-backend",
  process.env.E2E_WORKER_CONTAINER ?? "spaceworks-worker"];

function logSince(since: string): string {
  return containers.map(container => {
    const run = spawnSync("docker", ["logs", "--since", since, container], {
      encoding: "utf8", maxBuffer: 64 * 1024 * 1024,
    });
    return [run.stdout ?? "", run.stderr ?? ""].join("\n");
  }).join("\n");
}

function decodePart(part: string) {
  const transferEncoding = part.match(/^Content-Transfer-Encoding:[ \t]*(\S+)/im);
  if (transferEncoding?.index == null) return part;
  const start = part.indexOf("\n\n", transferEncoding.index);
  if (start < 0) return part;
  const body = part.slice(start + 2);
  if (transferEncoding[1].toLowerCase() === "base64") {
    const encoded = body.match(/^[\da-z+/=]+(?:\n[\da-z+/=]+)*/i)?.[0];
    return encoded ? Buffer.from(encoded, "base64").toString("utf8") : "";
  }
  if (transferEncoding[1].toLowerCase() === "quoted-printable") {
    return body.replace(/=\n/g, "").replace(/=([\da-f]{2})/gi,
      (_, hex: string) => String.fromCharCode(Number.parseInt(hex, 16)));
  }
  return body;
}

function decodeMessage(message: string) {
  return message.replace(/\r\n/g, "\n").split(/^--=+[^\n]*\n/m).map(decodePart).join("\n");
}

function extractLink(message: string, pathPrefix: string) {
  for (const match of message.matchAll(/https?:\/\/[^\s<>"']+/g)) {
    const url = new URL(match[0]);
    if (url.pathname.startsWith(pathPrefix)) return url.pathname + url.search + url.hash;
  }
  return undefined;
}

export function linkFromConsoleMessage(message: string, pathPrefix: string) {
  const link = extractLink(decodeMessage(message), pathPrefix);
  expect(Boolean(link), `Expected ${pathPrefix} in the seeded console mail`).toBe(true);
  return link!;
}

function messages(since: string, email: string, subject: string) {
  return logSince(since).replace(/\r\n/g, "\n").split(/^-{79}\s*$/m).flatMap(message => {
    const recipient = message.match(/^To:\s*(.+)$/m)?.[1].trim().toLowerCase();
    const title = message.match(/^Subject:\s*(.+)$/m)?.[1].trim();
    if (recipient !== email.toLowerCase() || title !== subject) return [];
    return [decodeMessage(message)];
  });
}

/** Watch before issuing the action, so a previous message to the same address cannot satisfy the test. */
export function watchConsoleMail(email: string, subject: string) {
  const since = new Date(Date.now() - 60_000).toISOString();
  const before = messages(since, email, subject).length;
  async function read(extract: (message: string) => string | undefined) {
    let value: string | undefined;
    await expect.poll(() => {
      value = messages(since, email, subject).slice(before).map(extract).filter(Boolean).at(-1);
      return Boolean(value);
    }, { message: `Expected “${subject}” for ${email} in the dev console mail logs`, timeout: 30_000 }).toBe(true);
    return value!;
  }
  return {
    code: () => read(message => message.match(/^\s*(\d{6})\s*$/m)?.[1]),
    link: (pathPrefix: string) => read(message => extractLink(message, pathPrefix)),
  };
}
