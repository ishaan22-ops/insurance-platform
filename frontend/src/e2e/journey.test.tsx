/**
 * UI end-to-end journey against a running platform (opt-in):
 *
 *   python scripts/dev.py && (cd frontend && npm run dev)
 *   E2E_BASE=http://localhost:5173 npm test
 *
 * Renders the real app in jsdom and drives it like a user (typing, clicking, uploading). API
 * calls go through the Vite proxy to the real services, so this verifies every screen of the
 * customer and adjuster flows end to end, including the asynchronous fraud and document events.
 */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterAll, beforeAll, describe, expect, it } from "vitest";

import { App } from "../App";

const BASE = process.env.E2E_BASE;
const ADJUSTER = { email: "adjuster@insurer.example", password: "Adjuster123" };
const SLOW = { timeout: 25_000 };

/** jsdom has no fetch; route relative URLs to the dev server via Node's fetch. jsdom's FormData
 *  isn't understood by Node's fetch, so multipart bodies are encoded here. */
function installFetch(base: string) {
  const nodeFetch = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const headers = new Headers(init.headers);
    let body = init.body;
    if (body instanceof FormData) {
      const boundary = `----e2e${Math.random().toString(16).slice(2)}`;
      const parts: Uint8Array[] = [];
      const enc = new TextEncoder();
      for (const [name, value] of body.entries()) {
        if (typeof value === "string") {
          parts.push(enc.encode(`--${boundary}\r\nContent-Disposition: form-data; name="${name}"\r\n\r\n${value}\r\n`));
        } else {
          const bytes = new Uint8Array(await readBlob(value));
          parts.push(enc.encode(`--${boundary}\r\nContent-Disposition: form-data; name="${name}"; filename="${value.name}"\r\n`
            + `Content-Type: ${value.type || "application/octet-stream"}\r\n\r\n`), bytes, enc.encode("\r\n"));
        }
      }
      parts.push(enc.encode(`--${boundary}--\r\n`));
      body = new Blob(parts as BlobPart[]) as unknown as BodyInit;
      body = new Uint8Array(await (body as unknown as Blob).arrayBuffer());
      headers.set("Content-Type", `multipart/form-data; boundary=${boundary}`);
    }
    return nodeFetch(new URL(String(input), base), { ...init, headers, body });
  }) as typeof fetch;
}

function readBlob(blob: Blob): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

function makePdf(text: string): Uint8Array {
  const stream = `BT /F1 10 Tf 20 800 Td (${text.replace(/[()]/g, "\\$&")}) Tj ET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
  ];
  let out = "%PDF-1.4\n";
  const offsets: number[] = [];
  objects.forEach((body, i) => {
    offsets.push(out.length);
    out += `${i + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  out += offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("");
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return new TextEncoder().encode(out);
}

const fill = (labelText: string | RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(labelText), { target: { value } });

describe.skipIf(!BASE)("UI journey against the running platform", () => {
  const user = userEvent.setup();
  const run = Math.floor(Math.random() * 90_000) + 10_000;
  const email = `ui${run}@example.com`;
  const reg = `KA01UI${String(run % 10_000).padStart(4, "0")}`;
  const today = new Date();
  const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

  beforeAll(() => {
    installFetch(BASE!);
    sessionStorage.clear();
    window.history.pushState({}, "", "/");
  });
  afterAll(cleanup);

  it("customer buys, claims and uploads; adjuster reviews and approves", { timeout: 180_000 }, async () => {
    render(<App />);

    // --- register and sign in --------------------------------------------------------------
    await user.click(await screen.findByRole("link", { name: "Create an account" }));
    fill("Full name", "Uma Tester");
    fill(/Date of birth/, "1991-05-20");
    fill(/Mobile number/, "9876543210");
    fill("Address line 1", "12 MG Road");
    fill("City", "Bengaluru");
    fill("State", "Karnataka");
    fill("PIN code", "560001");
    fill("Email", email);
    fill(/^Password/, "Secret123");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText(new RegExp(`Account created for ${email}`), {}, SLOW)).toBeTruthy();

    fill("Email", email);
    fill("Password", "Secret123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Hello, Uma" }, SLOW)).toBeTruthy();

    // --- quote and buy a policy ---------------------------------------------------------------
    await user.click(screen.getByRole("link", { name: "Buy a policy" }));
    fill(/Registration number/, reg);
    fill("Make", "Hyundai");
    fill("Model", "i20");
    fill("Year of manufacture", String(today.getFullYear() - 1));
    fill("Engine (cc)", "1197");
    fill(/Ex-showroom price/, "800000");
    fill("Claim-free years", "2");
    await user.click(screen.getByRole("button", { name: "Get quote" }));
    expect(await screen.findByText("Total premium", {}, SLOW)).toBeTruthy();
    expect(screen.getByText("No-claim bonus (25%)")).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Buy this policy" }));
    expect(await screen.findByText(/Your policy is active/, {}, SLOW)).toBeTruthy();

    // --- file a high-risk claim ---------------------------------------------------------------
    await user.click(screen.getByRole("link", { name: "File a claim" }));
    await screen.findByRole("heading", { name: "File a claim" }, SLOW);
    fill(/Amount you're claiming/, "80000");
    fill("Date of incident", iso(today));
    fill("Time (optional)", "23:30");
    fill("Location", "Outer Ring Road, Bengaluru");
    fill(/Describe the incident/, "Hit a divider late at night; bumper and headlamp broken.");
    fill("Witnesses (optional)", "0");
    expect(screen.getByText(/An FIR is required for this claim/)).toBeTruthy(); // live rule hint
    fill(/^FIR number/, "KA/BLR/2026/77");
    await user.click(screen.getByRole("button", { name: "Submit claim" }));
    const heading = await screen.findByRole("heading", { name: /^Claim CLM-/ }, SLOW);
    const claimNumber = heading.textContent!.replace("Claim ", "");
    expect(screen.getByText(/Please upload your FIR/)).toBeTruthy();

    // --- upload the FIR and watch it validate ---------------------------------------------
    const pdf = makePdf(`FIRST INFORMATION REPORT P.S. Indiranagar. FIR No. 77/2026 Date `
      + `${String(today.getDate()).padStart(2, "0")}/${String(today.getMonth() + 1).padStart(2, "0")}/${today.getFullYear()}. `
      + `Complainant: Uma Tester. Vehicle ${reg} damaged.`);
    await user.upload(screen.getByLabelText("File"), new File([pdf as BlobPart], "fir.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByText("fir.pdf", {}, SLOW)).toBeTruthy();
    await waitFor(() => expect(screen.getByText("Valid")).toBeTruthy(), SLOW);
    expect(screen.queryByText(/risk/i)).toBeNull(); // customers never see fraud data

    // --- adjuster: queue -> claim -> blocked approval -> clear review -> approve ----------
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    fill("Email", ADJUSTER.email);
    fill("Password", ADJUSTER.password);
    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Claims queue" }, SLOW)).toBeTruthy();
    await user.click(await screen.findByRole("link", { name: claimNumber }, SLOW));

    await waitFor(() => expect(screen.getByText("High risk")).toBeTruthy(), SLOW);
    expect(screen.getByText("Early claim")).toBeTruthy();
    expect(screen.getByText("Night incident no witness")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Start review" }));
    expect(await screen.findByText("Claim moved to in review.", {}, SLOW)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("A fraud review must be cleared before approval", {}, SLOW)).toBeTruthy();

    fill(/Review notes/, "Police report and garage estimate verified.");
    await user.click(screen.getByRole("button", { name: "Clear review" }));
    expect(await screen.findByText("Fraud review cleared.", {}, SLOW)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Claim moved to approved.", {}, SLOW)).toBeTruthy();

    await user.click(screen.getByRole("link", { name: /Fraud alerts/ }));
    const alerts = await screen.findByRole("heading", { name: "Fraud alerts" }, SLOW);
    expect(alerts).toBeTruthy();
    await waitFor(() => expect(screen.getByText(`Fraud review required: ${claimNumber}`)).toBeTruthy(), SLOW);

    // --- customer sees the outcome ----------------------------------------------------------
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    fill("Email", email);
    fill("Password", "Secret123");
    await user.click(await screen.findByRole("button", { name: "Sign in" }));
    await screen.findByRole("heading", { name: "Hello, Uma" }, SLOW);
    await user.click(screen.getByRole("link", { name: /Notifications/ }));
    await waitFor(() => expect(screen.getByText(`Claim ${claimNumber} approved`)).toBeTruthy(), SLOW);
    const list = screen.getAllByRole("article");
    expect(within(list[0]).getByText(/has been approved/)).toBeTruthy();
  });
});
